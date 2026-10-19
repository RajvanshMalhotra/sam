// "Hey Sam" for the browser: a line-for-line port of the phone's OwwPipeline + WakeDetector
// (android/app/src/main/java/ai/sam/app/wake). Same three ONNX models, same settings.

export const CHUNK = 1280;                 // 80 ms at 16 kHz: one embedding per chunk
const MEL_INPUT = CHUNK + 160 * 3;         // the chunk plus three 10 ms hops of context
const MEL_WINDOW = 76;

export async function loadModels(ort, base) {
  const open = async (name) => ort.InferenceSession.create(
    new Uint8Array(await (await fetch(`${base}/${name}`)).arrayBuffer()));
  const [mel, emb, wake] = await Promise.all(
    ["melspectrogram.onnx", "embedding_model.onnx", "hey_sam.onnx"].map(open));
  return modelsFromSessions(ort, mel, emb, wake);
}

export function modelsFromSessions(ort, mel, emb, wake) {
  const run = async (session, data, dims) => {
    const out = await session.run({ [session.inputNames[0]]: new ort.Tensor("float32", data, dims) });
    return out[session.outputNames[0]];
  };
  const featureFrames = 16;
  return {
    featureFrames,
    async melspectrogram(samples) {            // -> frames of 32, before x/10+2
      const t = await run(mel, samples, [1, samples.length]);
      const n = t.dims[2], frames = [];
      for (let i = 0; i < n; i++) frames.push(t.data.slice(i * 32, (i + 1) * 32));
      return frames;
    },
    async embed(window) {                      // 76 x 32 -> 96
      const flat = new Float32Array(MEL_WINDOW * 32);
      window.forEach((f, i) => flat.set(f, i * 32));
      return (await run(emb, flat, [1, MEL_WINDOW, 32, 1])).data.slice(0, 96);
    },
    async score(features) {                    // featureFrames x 96 -> probability
      const flat = new Float32Array(features.length * 96);
      features.forEach((f, i) => flat.set(f, i * 96));
      return (await run(wake, flat, [1, features.length, 96])).data[0];
    },
  };
}

export class OwwPipeline {
  constructor(models) { this.models = models; this.reset(); }

  reset() { this.recent = new Float32Array(0); this.mel = []; this.features = []; }

  async process(chunk) {                       // Int16Array(1280) -> score
    const joined = new Float32Array(this.recent.length + CHUNK);
    joined.set(this.recent);
    for (let i = 0; i < CHUNK; i++) joined[this.recent.length + i] = chunk[i];
    this.recent = joined.slice(Math.max(0, joined.length - MEL_INPUT));

    for (const frame of await this.models.melspectrogram(this.recent)) {
      this.mel.push(frame.map((v) => v / 10 + 2));
    }
    while (this.mel.length > MEL_WINDOW) this.mel.shift();
    if (this.mel.length < MEL_WINDOW) return 0;

    this.features.push(await this.models.embed(this.mel));
    while (this.features.length > this.models.featureFrames) this.features.shift();
    if (this.features.length < this.models.featureFrames) return 0;
    return this.models.score(this.features);
  }
}

// 0.4 (was 0.5) on 2026-10-19, like the phone's WakeWord.THRESHOLD: more "Hey Sam"s caught in road noise
export const WAKE_THRESHOLD = 0.4;

export class WakeDetector {
  constructor(score, { threshold = WAKE_THRESHOLD, patience = 1, refractoryChunks = 25 } = {}) {
    Object.assign(this, { score, threshold, patience, refractoryChunks });
    this.buf = new Int16Array(CHUNK); this.fill = 0; this.run = 0; this.cooldown = 0; this.lastScore = 0;
  }

  async offer(frame) {                         // any frame size; true when "Hey Sam" fires
    let fired = false;
    for (let i = 0; i < frame.length; i++) {
      this.buf[this.fill++] = frame[i];
      if (this.fill === CHUNK) {
        this.fill = 0;
        if (await this.onChunk(this.buf.slice())) fired = true;
      }
    }
    return fired;
  }

  async onChunk(chunk) {
    this.lastScore = await this.score(chunk);
    if (this.cooldown > 0) { this.cooldown--; return false; }
    this.run = this.lastScore >= this.threshold ? this.run + 1 : 0;
    if (this.run >= this.patience) { this.run = 0; this.cooldown = this.refractoryChunks; return true; }
    return false;
  }
}

// The user's own "Hey Sam" (infra/hpc/oww/personal.py): a logistic regression on the same 16 x 96 window the
// shared model scores. Its probability is mapped so that its threshold lands on the shared model's, and
// Sam wakes on whichever is higher: the shared model for anyone, this one for the user.
export class PersonalWake {
  constructor(m) {
    Object.assign(this, { threshold: m.threshold, bias: m.bias, clips: m.stats?.clips ?? 0 });
    this.mean = Float32Array.from(m.mean); this.scale = Float32Array.from(m.scale); this.coef = Float32Array.from(m.coef);
  }

  prob(features) {                             // 16 frames of 96 → probability that this is the user's "Hey Sam"
    let z = this.bias, k = 0;
    for (const frame of features) {
      for (let j = 0; j < frame.length; j++, k++) z += ((frame[j] - this.mean[k]) / this.scale[k]) * this.coef[k];
    }
    return 1 / (1 + Math.exp(-z));
  }

  score(base, features) {
    if (features.length < 16) return base;
    const p = this.prob(features), t = this.threshold;
    const w = WAKE_THRESHOLD;
    return Math.max(base, p < t ? w * p / t : w + (1 - w) * (p - t) / (1 - t));
  }
}
