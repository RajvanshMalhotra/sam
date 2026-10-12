// Silero VAD v5 (MIT) for the browser: a port of the phone's SileroVad.kt, itself a mirror of the
// official OnnxWrapper (64 samples of context, recurrent state carried across 512-sample frames).
const FRAME = 512, CONTEXT = 64;

export class SileroVad {
  static async load(ort, url) {
    return new SileroVad(ort, await ort.InferenceSession.create(new Uint8Array(await (await fetch(url)).arrayBuffer())));
  }

  constructor(ort, session) {
    this.ort = ort; this.session = session;
    this.state = new Float32Array(2 * 128);
    this.input = new Float32Array(CONTEXT + FRAME);
    this.sr = new ort.Tensor("int64", BigInt64Array.from([16000n]), []);
  }

  async prob(frame) {                         // Int16Array(512) -> probability the frame is speech
    for (let i = 0; i < FRAME; i++) this.input[CONTEXT + i] = frame[i] / 32768;
    const out = await this.session.run({
      input: new this.ort.Tensor("float32", this.input.slice(), [1, CONTEXT + FRAME]),
      state: new this.ort.Tensor("float32", this.state, [2, 1, 128]),
      sr: this.sr,
    });
    this.state = out.stateN.data.slice();
    this.input.copyWithin(0, FRAME, FRAME + CONTEXT);   // the last 64 samples become the next context
    return out.output.data[0];
  }
}
