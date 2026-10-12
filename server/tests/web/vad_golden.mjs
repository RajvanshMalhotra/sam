// The browser VAD must match the official silero-vad 5.1.2 wrapper on the golden clip.
// Needs onnxruntime-node; run from a dir where it's installed:
//   node /path/to/server/tests/web/vad_golden.mjs <repo root>
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";

const ort = createRequire(join(process.cwd(), "x.js"))("onnxruntime-node");
const root = process.argv[2];
const { SileroVad } = await import(join(root, "server/sam/web/vad.js"));
const vad = new SileroVad(ort, await ort.InferenceSession.create(readFileSync(join(root, "android/app/src/main/assets/vad/silero_vad.onnx"))));
const raw = readFileSync(join(root, "android/app/src/test/resources/oww/golden_clip.pcm"));
const clip = new Int16Array(raw.buffer, raw.byteOffset, raw.length / 2);
const expected = readFileSync(join(root, "android/app/src/test/resources/vad/golden_probs.txt"), "utf8").trim().split("\n").map(Number);
let worst = 0;
for (let i = 0; i < expected.length; i++) worst = Math.max(worst, Math.abs(await vad.prob(clip.slice(i * 512, (i + 1) * 512)) - expected[i]));
console.log(`max diff from Python ${worst.toExponential(2)} over ${expected.length} frames`);
if (worst > 2e-3) { console.error("FAIL"); process.exit(1); }
console.log("PASS");
