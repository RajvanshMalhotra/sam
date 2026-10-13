// Browser stand-in for the phone app: same messages, same wake word, same listening rules
// (ListenController + EndpointDetector + UtteranceGate in android/app/src/main/java/ai/sam/app).
import { loadModels, OwwPipeline, WakeDetector } from "./oww.js";
import { SileroVad } from "./vad.js";

const $ = (id) => document.getElementById(id);
const FRAME = 512;                       // 32 ms at 16 kHz, like MicLoop
const FRAME_MS = 32;
const BARGE_IN_SCORE = 0.8;              // a clear "Hey Sam" interrupts Sam; a borderline one is likely his own voice
const FOLLOW_UP_MS = 5000;               // after Sam answers, just speaking starts the next turn
const SPEECH_FRAMES = 3;                 // ~100 ms of speech starts a follow-up turn

// ---- end of speech (EndpointDetector): from the VAD's speech probability --------------
const SPEECH = 0.5, SILENCE = 0.35;      // hysteresis: in-between frames neither end nor extend
class Endpoint {
  constructor({ silenceMsToEnd = 1000, noSpeechTimeoutMs = 6000, maxUtteranceMs = 20000 } = {}) {
    Object.assign(this, { silenceMsToEnd, noSpeechTimeoutMs, maxUtteranceMs });
  }
  reset() { this.elapsed = 0; this.silence = 0; this.heard = false; }
  feed(prob) {                           // "continue" | "end" | "no_speech"
    this.elapsed += FRAME_MS;
    if (prob >= SPEECH) { this.heard = true; this.silence = 0; } else if (prob < SILENCE && this.heard) this.silence += FRAME_MS;
    if (this.heard && this.silence >= this.silenceMsToEnd) return "end";
    if (this.elapsed >= this.maxUtteranceMs) return this.heard ? "end" : "no_speech";
    if (!this.heard && this.elapsed >= this.noSpeechTimeoutMs) return "no_speech";
    return "continue";
  }
}

// ---- Sam's voice (Player + UtteranceGate) ----------------------------------------
class Player {
  constructor() { this.ctx = new AudioContext(); this.next = 0; this.open = false; this.rate = 24000; this.sources = new Set(); }
  begin(msg) {
    this.open = !msg.expires_at || msg.expires_at > Date.now() / 1000;   // stale replies are skipped
    this.rate = msg.sample_rate;
    return this.open;
  }
  push(bytes) {
    if (!this.open || bytes.byteLength < 2) return;
    const pcm = new Int16Array(bytes, 0, bytes.byteLength >> 1);
    const buf = this.ctx.createBuffer(1, pcm.length, this.rate);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
    const src = this.ctx.createBufferSource();
    src.buffer = buf; src.connect(this.ctx.destination);
    this.sources.add(src); src.onended = () => this.sources.delete(src);
    this.next = Math.max(this.next, this.ctx.currentTime + 0.05);
    src.start(this.next); this.next += buf.duration;
  }
  end() { this.open = false; }
  stop() {                               // the user said "Hey Sam" over Sam
    this.open = false; this.next = 0;
    for (const src of this.sources) src.stop();
    this.sources.clear();
  }
  busy() { return this.open || this.ctx.currentTime < this.next; }
  earcon() {
    const o = this.ctx.createOscillator(), g = this.ctx.createGain();
    o.frequency.value = 880; g.gain.value = 0.15; o.connect(g).connect(this.ctx.destination);
    o.start(); o.stop(this.ctx.currentTime + 0.12);
  }
}

// ---- page state ------------------------------------------------------------------
let connectedThisTrip = false;
let ws = null, wanted = false, player = null, wake = null, vad = null, mode = "simple";
let state = "idle", wasBusy = false, followUpMs = 0, preRoll = [];
const endpoint = new Endpoint();
const frames = [];
let pumping = false;
let peak = 0, peakAt = 0;                // best "Hey Sam" score of the last 2 s, shown under the meter

function say(kind, html) {
  const div = document.createElement("div");
  div.className = `msg ${kind}`; div.innerHTML = html;
  $("chat").append(div); $("chat").scrollTop = $("chat").scrollHeight;
}
const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const send = (obj) => ws?.readyState === 1 && ws.send(JSON.stringify(obj));
function showState() {
  $("state").textContent = !wanted ? "Not started"
    : state === "streaming" ? "Listening…" : player?.busy() ? "Sam is speaking"
    : state === "follow_up" ? "Go ahead — or say “Hey Sam” later" : "Waiting for “Hey Sam”";
}
function setMode(m) {
  mode = m; $("modePill").textContent = `mode: ${m}`;
  document.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === m)));
}

// ---- connection --------------------------------------------------------------------
function connect() {
  const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`;
  ws = new WebSocket(url, ["sam", $("token").value.trim()]);
  ws.binaryType = "arraybuffer";
  ws.onopen = () => {
    $("conn").textContent = "connected"; $("conn").classList.add("on");
    send({ type: "trip.start", user_id: $("user").value.trim() || "driver", mode });
    sendContext();
  };
  ws.addEventListener("open", () => { connectedThisTrip = true; });
  ws.onclose = () => {
    $("conn").textContent = "offline"; $("conn").classList.remove("on");
    if (!wanted) return;
    // a trip that never connected has a bad token; one that did just lost the server — keep trying
    if (!connectedThisTrip) { stop(); say("sys", "Couldn't connect — check the access token."); return; }
    $("conn").textContent = "reconnecting…"; setTimeout(connect, 2000);   // like the phone
  };
  ws.onmessage = (e) => (typeof e.data === "string" ? onMessage(JSON.parse(e.data)) : player.push(e.data));
}

function onMessage(m) {
  switch (m.type) {
    case "mode.changed": setMode(m.mode); say("sys", `Mode: ${m.mode}`); break;
    case "utterance.start": if (player.begin(m)) say("sam", esc(m.text)); break;
    case "utterance.end": player.end(); break;
    case "navigate": {
      const p = (x) => `${x.lat},${x.lng}`;
      let url = `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(p(m.destination))}`;
      if (m.waypoints.length) url += `&waypoints=${encodeURIComponent(m.waypoints.map(p).join("|"))}`;
      url += "&travelmode=driving&dir_action=navigate";
      const stops = m.waypoints.map((w) => esc(w.label)).join(", ");
      say("sys", `Navigation → <a href="${url}" target="_blank" rel="noopener">${esc(m.destination.label)}</a>${stops ? ` via ${stops}` : ""}`);
      route = [...m.waypoints, m.destination].map(p).join("+to:");
      showMap();
      break;
    }
    case "debug.transcript": say("you", esc(m.text)); break;
    case "debug.latency": $("latency").textContent = Object.entries(m.stages).map(([k, v]) => `${k} ${v}`).join(" · "); break;
    case "error": say("sys", `Server: ${esc(m.message)}`); break;
  }
  showState();
}

// ---- map: what the phone shows in Google Maps ------------------------------------------
let route = null, mapShown = "";
function showMap() {
  const p = position();
  if (!p) return;
  const here = `${p.lat.toFixed(4)},${p.lng.toFixed(4)}`;
  const src = route ? `https://maps.google.com/maps?saddr=${here}&daddr=${encodeURIComponent(route)}&output=embed`
                    : `https://maps.google.com/maps?q=${here}&z=14&output=embed`;
  if (src !== mapShown) { $("map").src = src; mapShown = src; }
}

// ---- location (sent every 2 s, like the phone) ---------------------------------------
let gps = null;
function position() {
  const v = $("place").value, speed = Number($("speed").value);
  if (v !== "gps") { const [lat, lng] = v.split(",").map(Number); return { lat, lng, speed }; }
  return gps && { lat: gps.latitude, lng: gps.longitude, speed: gps.speed != null ? gps.speed * 3.6 : speed };
}
function sendContext() {
  const p = position();
  $("where").textContent = p ? `Sending ${p.lat.toFixed(4)}, ${p.lng.toFixed(4)} at ${Math.round(p.speed)} km/h` : "Waiting for this device's location…";
  if (p) send({ type: "context", lat: p.lat, lng: p.lng, speed_kmh: p.speed, heading: 0, is_parked: p.speed < 2 });
  if (!route) showMap();
}
$("place").onchange = () => {
  if ($("place").value === "gps" && !gps) navigator.geolocation?.watchPosition((pos) => { gps = pos.coords; }, () => say("sys", "Location permission denied."));
  sendContext();
};
$("speed").oninput = () => { $("speedVal").textContent = $("speed").value; };
setInterval(() => wanted && sendContext(), 2000);

// ---- microphone → wake word → streaming (ListenController) ---------------------------
function listen() {
  state = "streaming"; endpoint.reset(); send({ type: "event.wake" });
}

async function pump() {
  if (pumping) return;
  pumping = true;
  while (frames.length) {
    const frame = frames.shift();
    const heard = await wake.offer(frame);       // fed every frame, like the phone
    const speech = await vad.prob(frame);
    $("score").style.transform = `scaleX(${Math.min(1, wake.lastScore)})`;
    const busy = player.busy(), samJustStopped = wasBusy && !busy;
    showWakeInfo(busy);
    wasBusy = busy;
    if (state !== "streaming") {
      if (heard && (!busy || wake.lastScore >= BARGE_IN_SCORE)) {
        if (busy) { player.stop(); say("sys", "Interrupted Sam"); }
        listen(); player.earcon(); say("you", "<em>Hey Sam…</em>");
      } else if (busy) {
        state = "idle";
      } else if (samJustStopped) {
        state = "follow_up"; followUpMs = 0; preRoll = [];
      } else if (state === "follow_up") {
        followUpMs += FRAME_MS;
        if (speech >= SPEECH) preRoll.push(frame); else preRoll = [];
        if (preRoll.length >= SPEECH_FRAMES) {           // nothing is sent until the user speaks
          listen(); say("you", "<em>(follow-up)</em>");
          for (const f of preRoll) { endpoint.feed(SPEECH); ws?.readyState === 1 && ws.send(f.buffer.slice(0)); }
          preRoll = [];
        } else if (followUpMs >= FOLLOW_UP_MS) state = "idle";
      }
    } else {
      if (ws?.readyState === 1) ws.send(frame.buffer.slice(0));
      const r = endpoint.feed(speech);
      if (r !== "continue") {
        send({ type: "audio.end" }); state = "idle";
        if (r === "no_speech") say("sys", "Didn't hear a question.");
      }
    }
    showState();
  }
  pumping = false;
}

// what decides whether "Hey Sam" fires: its score, how far behind the mic we are, and whether Sam is speaking
function showWakeInfo(busy) {
  const now = performance.now();
  if (wake.lastScore >= peak || now - peakAt > 2000) { peak = wake.lastScore; peakAt = now; }
  $("wakeInfo").textContent = `“Hey Sam” best ${peak.toFixed(2)} (needs ${busy ? BARGE_IN_SCORE : wake.threshold})`
    + ` · ${frames.length * FRAME_MS} ms behind the mic · ${busy ? "Sam speaking" : "Sam quiet"}`;
}

async function startMic() {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: false, autoGainControl: true } });
  const ctx = new AudioContext({ sampleRate: 16000 });
  const worklet = `registerProcessor("tap", class extends AudioWorkletProcessor {
    process(inputs) { const c = inputs[0][0]; if (c) this.port.postMessage(c.slice(0)); return true; } });`;
  await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([worklet], { type: "text/javascript" })));
  const tap = new AudioWorkletNode(ctx, "tap");
  ctx.createMediaStreamSource(stream).connect(tap);
  let acc = new Int16Array(FRAME), fill = 0;
  tap.port.onmessage = ({ data }) => {
    for (let i = 0; i < data.length; i++) {
      acc[fill++] = Math.max(-32768, Math.min(32767, Math.round(data[i] * 32767)));
      if (fill === FRAME) { frames.push(acc); acc = new Int16Array(FRAME); fill = 0; }
    }
    pump();
  };
}

// ---- controls ------------------------------------------------------------------------
function stop() {
  wanted = false; state = "idle"; route = null; ws?.close(); $("start").textContent = "Start trip"; showState();
}
try { $("token").value = localStorage.getItem("sam.token") || ""; } catch {}
setMode("simple");
showMap();
document.querySelectorAll("[data-mode]").forEach((b) => (b.onclick = () => (wanted ? send({ type: "mode.set", mode: b.dataset.mode }) : setMode(b.dataset.mode))));
$("say").onsubmit = (e) => {
  e.preventDefault();
  const text = $("typed").value.trim();
  if (!text || !wanted) return;
  send({ type: "debug.text", text }); say("you", esc(text)); $("typed").value = "";
};
$("start").onclick = async () => {
  if (wanted) { stop(); return; }
  // an empty token would be an empty WebSocket subprotocol, which the browser refuses outright
  if (!$("token").value.trim()) { say("sys", "Enter the access token first."); $("token").focus(); return; }
  try { localStorage.setItem("sam.token", $("token").value.trim()); } catch {}
  $("start").disabled = true; $("state").textContent = "Loading the wake word…";
  try {
    player ??= new Player();
    await player.ctx.resume();
    if (!wake) {
      ort.env.wasm.wasmPaths = "https://cdn.jsdelivr.net/npm/onnxruntime-web@1.30.0/dist/";
      const pipeline = new OwwPipeline(await loadModels(ort, "oww"));
      wake = new WakeDetector((chunk) => pipeline.process(chunk));
      vad = await SileroVad.load(ort, "vad/silero_vad.onnx");
      await startMic();
    }
    wanted = true; connectedThisTrip = false; connect();
    $("start").textContent = "End trip";
  } catch (err) {
    say("sys", `Couldn't start: ${esc(String(err))}`);
  }
  $("start").disabled = false; showState();
};
