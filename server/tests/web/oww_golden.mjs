// The browser wake word must match openWakeWord's Python scores on the phone's golden clip.
// Needs onnxruntime-node (same API as onnxruntime-web). From a dir where it's installed:
//   node /path/to/server/tests/web/oww_golden.mjs <repo root>
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";

const ort = createRequire(join(process.cwd(), "x.js"))("onnxruntime-node");
const root = process.argv[2];
const { OwwPipeline, CHUNK, modelsFromSessions } = await import(join(root, "server/sam/web/oww.js"));
const assets = join(root, "android/app/src/main/assets/oww");
const res = join(root, "android/app/src/test/resources/oww");
const open = (n) => ort.InferenceSession.create(readFileSync(join(assets, n)));
const models = modelsFromSessions(ort, await open("melspectrogram.onnx"),
  await open("embedding_model.onnx"), await open("hey_sam.onnx"));

const raw = readFileSync(join(res, "golden_clip.pcm"));
const clip = new Int16Array(raw.buffer, raw.byteOffset, raw.length / 2);
const expected = readFileSync(join(res, "golden_scores.txt"), "utf8").trim().split("\n").map(Number);
const pipeline = new OwwPipeline(models);
let worst = 0, peak = 0;
for (let i = 0; i * CHUNK < clip.length; i++) {
  const s = await pipeline.process(clip.slice(i * CHUNK, (i + 1) * CHUNK));
  if (i >= 24) worst = Math.max(worst, Math.abs(s - expected[i]));
  peak = Math.max(peak, s);
}
console.log(`max diff from Python ${worst.toExponential(2)}, peak ${peak.toFixed(3)}`);
if (worst > 2e-3 || peak < 0.5) { console.error("FAIL"); process.exit(1); }
console.log("PASS");
