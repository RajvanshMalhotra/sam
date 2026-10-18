// Browser stand-in for the phone app: same messages, same wake word, same listening rules
// (ListenController + EndpointDetector + UtteranceGate in android/app/src/main/java/ai/sam/app).
import { loadModels, OwwPipeline, PersonalWake, WakeDetector } from "./oww.js";
import { SileroVad } from "./vad.js";
import { Hearing } from "./hearing.js";

const $ = (id) => document.getElementById(id);
const FRAME = 512;                       // 32 ms at 16 kHz, like MicLoop
const FRAME_MS = 32;
const BARGE_IN_SCORE = 0.8;              // a clear "Hey Sam" interrupts Sam; a borderline one is likely his own voice
const FOLLOW_UP_MS = 5000;               // after Sam answers, just speaking starts the next turn
const AFTER_STOP_MS = 8000;              // after "bas" / "chhodo" they're usually about to say what they want instead
let followUpLimit = FOLLOW_UP_MS, stoppedByUser = false;
const SPEECH_FRAMES = 3;                 // ~100 ms of speech starts a follow-up turn
// Talking over Sam stops him (not in Date mode) and is the next request; "bas karo" alone gets no answer.
// Stricter than a follow-up: his own voice leaking past echo cancellation must not cut him off.
// A short "stop" never gave 8 confident frames in a row (2026-10-14): 6 of the last 10 (~0.2 s in 0.3 s) now do.
const BARGE_SPEECH = 0.6, BARGE_FRAMES = 6, BARGE_WINDOW = 10;
const BARGE_SILENCE_MS = 700, BARGE_VERDICT_MS = 6000;   // a backchannel ends fast; no verdict in 6 s → Sam carries on
// Pausing on every 0.2 s of speech was too touchy (2026-10-14): Sam keeps talking through a short "haan" or a
// passenger's word, and only pauses once someone has talked over him this long. A short "bas" still stops him.
const BARGE_PAUSE_MS = 600;
let bargePending = false, bargeTimer = 0, bargePaused = false, bargeVoicedMs = 0;
const HOLD_MS = 2500;                      // after "…toh": this long to carry on before Sam answers what he has
let holding = false, holdBuf = [];

// ---- end of speech (EndpointDetector): from the VAD's speech probability --------------
const SPEECH = 0.5, SILENCE = 0.35;      // hysteresis: in-between frames neither end nor extend
class Endpoint {
  constructor({ silenceMsToEnd = 1000, noSpeechTimeoutMs = 6000, maxUtteranceMs = 40000 } = {}) {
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
    this.ctx.resume();                     // in case he was paused for a barge
  }
  pause() { this.ctx.suspend(); }               // the user is talking over Sam: hold him mid-word
  resume() { this.ctx.resume(); }
  busy() { return this.open || this.ctx.currentTime < this.next; }
  earcon() {
    const o = this.ctx.createOscillator(), g = this.ctx.createGain();
    o.frequency.value = 880; g.gain.value = 0.15; o.connect(g).connect(this.ctx.destination);
    o.start(); o.stop(this.ctx.currentTime + 0.12);
  }
}

// ---- overhearing (Trip/Date mode): lines said in the car without "Hey Sam" -----------------
// Each utterance the VAD finds gets a rough on-device transcript (Vosk, Hindi), checked against our phrase list
// (hearing.js, phrases.json); only matching lines go to the server, as audio, with a little of what came before.
// The rough transcript never leaves the page. Loaded lazily: the Vosk model is ~42 MB.
const VOSK_JS = "https://cdn.jsdelivr.net/npm/vosk-browser@0.0.8/dist/vosk.js";
const VOSK_MODEL = "vosk/vosk-model-small-hi-0.22.tar.gz";   // fetch with server/hearing/fetch_vosk.sh
const PRE_ROLL_FRAMES = Math.round(2000 / FRAME_MS);          // 2 s before the line, so Prisma hears its start

class Overhear {
  static async load() {
    await new Promise((ok, fail) => {
      const s = document.createElement("script");
      s.src = VOSK_JS; s.onload = ok; s.onerror = () => fail(new Error("couldn't load vosk-browser"));
      document.head.append(s);
    });
    const [hearing, model] = await Promise.all([Hearing.load("phrases.json"), Vosk.createModel(new URL(VOSK_MODEL, location.href).href)]);
    return new Overhear(hearing, model);
  }

  constructor(hearing, model) {
    this.hearing = hearing;
    this.rec = new model.KaldiRecognizer(16000);
    this.rec.on("result", (m) => { this.heard += " " + m.result.text; if (this.done) { this.done(this.heard.trim()); this.done = null; } });
    this.endpoint = new Endpoint({ silenceMsToEnd: 700, maxUtteranceMs: 15000 });
    this.reset();
  }

  reset() { this.recent = []; this.line = null; this.speechRun = 0; }

  feed(frame, speech) {                     // → the finished line's frames, or null
    if (this.done) return null;             // still transcribing the last line (~0.1 s); don't mix them up
    if (!this.line) {
      this.recent.push(frame);
      if (this.recent.length > PRE_ROLL_FRAMES) this.recent.shift();
      this.speechRun = speech >= SPEECH ? this.speechRun + 1 : 0;
      if (this.speechRun < SPEECH_FRAMES) return null;
      this.line = this.recent; this.recent = []; this.heard = ""; this.endpoint.reset();
      for (const f of this.line) this.accept(f);
      return null;
    }
    this.line.push(frame); this.accept(frame);
    if (this.endpoint.feed(speech) === "continue") return null;
    const line = this.line;
    this.reset();
    return line;
  }

  accept(frame) { this.rec.acceptWaveformFloat(Float32Array.from(frame, (s) => s / 32768), 16000); }

  transcript() { return new Promise((ok) => { this.done = ok; this.rec.retrieveFinalResult(); }); }
}

let overhear = null, overhearLoading = false;
async function startOverhearing() {
  if (overhear || overhearLoading) return;
  overhearLoading = true; say("sys", "Loading on-device listening (Vosk Hindi, ~42 MB)…");
  try { overhear = await Overhear.load(); say("sys", "Listening for likes, needs and dates — on this device until something counts"); }
  catch (err) { say("sys", `On-device listening unavailable: ${esc(String(err))}`); }
  overhearLoading = false;
}

async function judgeLine(frames) {
  const text = await overhear.transcript();
  if (!text) return;
  const { kind, trigger, phrase } = overhear.hearing.classify(text);
  say("sys", `Heard (rough, on this device): “${esc(text)}” → ${trigger ? `<b>${kind}</b> (“${esc(phrase)}”), sending` : "nothing, stays here"}`);
  if (!trigger || mode === "simple" || state !== "idle" || player.busy() || ws?.readyState !== 1) return;
  send({ type: "event.trigger", kind });
  for (const f of frames) ws.send(f.buffer.slice(0));
  send({ type: "audio.end" });
}

// ---- "Teach Sam your voice": ~10 "Hey Sam"s, a few near misses and 30 s of ordinary talk, trained on the server
const ENROLL_CLIPS = 10, TALK_S = 30;
const NEAR_MISSES = ["Hey Shyam", "Sameer", "Hey same", "Hey son", "Samay"];   // what must NOT wake Sam, in your voice
const MIN_CLIP_MS = 350, MAX_CLIP_MS = 3500, CLIP_END_SILENCE = 20;     // 640 ms of quiet ends a phrase
let personal = null, enroller = null;

class Enroller {
  constructor() {
    this.clips = []; this.near = []; this.talk = []; this.cur = null; this.quiet = 0; this.run = 0; this.recent = [];
    this.prompt();
  }
  prompt() {
    const n = this.clips.length, m = this.near.length;
    $("state").textContent = n < ENROLL_CLIPS ? `Say “Hey Sam” (${n + 1} of ${ENROLL_CLIPS})`
      : m < NEAR_MISSES.length ? `Now say “${NEAR_MISSES[m]}” (not Hey Sam)` : `Now just talk normally for ${TALK_S} s`;
  }
  feed(frame, speech) {
    if (this.checking) return;                          // a "Hey Sam" is being checked: wait for it
    if (this.near.length >= NEAR_MISSES.length) {      // ordinary talk: what Sam must not wake on
      this.talk.push(frame);
      const left = Math.ceil(TALK_S - this.talk.length * FRAME_MS / 1000);
      $("state").textContent = `Now just talk normally (about anything, without “Hey Sam”): ${left} s`;
      if (left <= 0) { enroller = null; upload(this.clips, this.near, this.talk); }
      return;
    }
    const clip = this.phrase(frame, speech);
    if (!clip) return;
    if (this.clips.length < ENROLL_CLIPS) {
      // only a clip that says "Hey Sam" counts: one user's 10 were all bits of a conversation (2026-10-18)
      this.checking = true; $("state").textContent = "Checking that one…";
      checkHeySam(clip).then(({ heard, hey_sam }) => {
        this.checking = false;
        if (enroller !== this) return;
        if (!hey_sam) {
          say("sys", heard ? `I heard “${esc(heard)}”, not “Hey Sam”. Say just “Hey Sam”, once.` : "I didn't catch that. Say “Hey Sam”, once.");
        } else {
          this.clips.push(clip); say("sys", `Got it (${this.clips.length} of ${ENROLL_CLIPS}).`);
          if (this.clips.length === ENROLL_CLIPS) say("sys", "Now a few that sound close but should NOT wake Sam, once each.");
        }
        this.prompt();
      });
      return;
    } else {
      this.near.push(clip); say("sys", `Got “${NEAR_MISSES[this.near.length - 1]}”.`);
    }
    this.prompt();
  }
  phrase(frame, speech) {                               // one short phrase between pauses, or null
    if (!this.cur) {
      this.recent.push(frame); if (this.recent.length > 10) this.recent.shift();
      this.run = speech >= SPEECH ? this.run + 1 : 0;
      if (this.run >= SPEECH_FRAMES) { this.cur = this.recent; this.recent = []; this.quiet = 0; }
      return null;
    }
    this.cur.push(frame);
    this.quiet = speech < SILENCE ? this.quiet + 1 : 0;
    const ms = this.cur.length * FRAME_MS;
    if (this.quiet < CLIP_END_SILENCE && ms < MAX_CLIP_MS + 700) return null;
    const clip = this.cur; this.cur = null; this.run = 0;
    const spoken = ms - this.quiet * FRAME_MS;
    if (spoken < MIN_CLIP_MS || spoken > MAX_CLIP_MS) { say("sys", "That one was too long or too short: just the phrase, once."); return null; }
    return clip.slice(0, clip.length - Math.max(0, this.quiet - 10));   // keep ~0.3 s of quiet after
  }
}

const authed = (init = {}) => ({ ...init, headers: { ...(init.headers || {}), Authorization: `Bearer ${$("token").value.trim()}` } });
const userId = () => $("user").value.trim() || "driver";
function b64(frames) {
  const all = new Int16Array(frames.reduce((n, f) => n + f.length, 0));
  let at = 0; for (const f of frames) { all.set(f, at); at += f.length; }
  const bytes = new Uint8Array(all.buffer); let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

async function checkHeySam(clip) {                       // → {heard, hey_sam}; unchecked clips never count
  try {
    const r = await fetch(`${location.origin}/wake/check`, authed({ method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pcm: b64(clip) }) }));
    return r.ok ? await r.json() : { heard: "", hey_sam: false };
  } catch { return { heard: "", hey_sam: false }; }
}

async function upload(clips, near, talk) {
  $("state").textContent = "Training on your voice (a few minutes)…"; say("sys", "Training “Hey Sam” on your voice — Sam keeps working meanwhile.");
  const r = await fetch(`${location.origin}/wake/enroll`, authed({ method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId(), positives: clips.map((c) => b64(c)), near: near.map((c) => b64(c)),
      talk: b64(talk) }) }));
  if (r.status !== 202) { say("sys", `Couldn't train: ${esc(await r.text())}`); showState(); return; }
  showState();
  for (let i = 0; i < 120; i++) {                       // up to 10 min
    await new Promise((ok) => setTimeout(ok, 5000));
    if (await loadPersonal(true) !== "training") return;
  }
}

async function loadPersonal(announce = false) {          // → "ready" | "training" | "none" | "failed"
  try {
    const r = await fetch(`${location.origin}/wake/personal?user_id=${encodeURIComponent(userId())}`, authed());
    if (r.status === 202) return "training";
    if (r.status === 404) { personal = null; return "none"; }
    if (!r.ok) { if (announce) say("sys", `Voice training failed: ${esc((await r.text()).slice(-300))}`); return "failed"; }
    const m = await r.json();
    personal = new PersonalWake(m);
    say("sys", `“Hey Sam” now also listens for your voice (${personal.clips} recordings,`
      + ` ${m.stats?.false_wakes_per_hour ?? "?"} false wakes/h on test audio).`);
    return "ready";
  } catch { return "none"; }
}

// ---- page state ------------------------------------------------------------------
let connectedThisTrip = false;
let ws = null, wanted = false, player = null, wake = null, vad = null, mode = "simple";
let state = "idle", wasBusy = false, followUpMs = 0, preRoll = [], bargeRoll = [], muted = false;
const endpoint = new Endpoint();
const frames = [];
let pumping = false;
let peak = 0, peakAt = 0;                // best "Hey Sam" score of the last 2 s, shown under the meter
let almost = 0;                          // best score of a "Hey Sam" that didn't fire, logged when it ends
const ALMOST = 0.15;

function say(kind, html) {
  const div = document.createElement("div");
  div.className = `msg ${kind}`; div.innerHTML = html;
  $("chat").append(div); $("chat").scrollTop = $("chat").scrollHeight;
}
const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
// every text field escaped, so a message's own words can be put in HTML (links to open on the test page)
const escAll = (m) => Object.fromEntries(Object.entries(m).map(([k, v]) => [k, typeof v === "string" ? esc(v) : v]));
const send = (obj) => ws?.readyState === 1 && ws.send(JSON.stringify(obj));
function showState() {
  $("state").textContent = !wanted ? "Not started" : muted ? "Muted: tap Unmute to talk to Sam"
    : state === "streaming" ? "Listening…" : player?.busy() ? "Sam is speaking"
    : state === "follow_up" ? "Go ahead — or say “Hey Sam” later" : "Waiting for “Hey Sam”";
}
function setMode(m) {
  mode = m; $("modePill").textContent = `mode: ${m}`;
  if (m !== "simple" && wanted) startOverhearing();
  overhear?.reset();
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
    case "barge.verdict": settleBarge(m.verdict); break;
    case "listen.more":                                   // stopped on "toh", "aur", "jahan": hear the rest, no "Hey Sam"
      if (state !== "streaming" && !player.busy()) {
        holding = true; state = "streaming"; endpoint.reset(); endpoint.noSpeechTimeoutMs = HOLD_MS;
        send({ type: "event.wake" }); say("sys", "(go on…)"); showState();
      }
      break;
    case "utterance.end": player.end(); break;
    case "navigate": {
      const p = (x) => `${x.lat},${x.lng}`;
      let url = `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(p(m.destination))}`;
      if (m.waypoints.length) url += `&waypoints=${encodeURIComponent(m.waypoints.map(p).join("|"))}`;
      url += "&travelmode=driving&dir_action=navigate";
      const stops = m.waypoints.map((w) => esc(w.label)).join(", ");
      say("sys", `Navigation → <a href="${url}" target="_blank" rel="noopener">${esc(m.destination.label)}</a>${stops ? ` via ${stops}` : ""}`);
      route = [...m.waypoints, m.destination].map(p).join("+to:");
      drive.load(m.path || [], m.waypoints);
      showMap();
      break;
    }
    case "debug.transcript": say("you", esc(m.text)); break;
    case "debug.overheard": say("you", `<em>overheard:</em> ${esc(m.text)} <span class="small">→ ${m.verdict}</span>`); break;
    case "debug.latency": $("latency").textContent = Object.entries(m.stages).map(([k, v]) => `${k} ${v}`).join(" · "); break;
    case "phone.action": say("sys", `Phone: ${phoneAction(escAll(m))}`); break;   // the phone's own apps do it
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

// ---- simulated drive: the car follows the real route, so reminders and stops can be tried at a desk ----
const FAST_FORWARD = 10;          // the car moves 10× the speed on the slider
const STOP_PAUSE_S = 150;         // parked this long at an added stop (the server counts a visit after 120 s)
const AT_STOP_M = 150;
function metres(a, b) {
  const r = Math.PI / 180, x = (b[1] - a[1]) * r * Math.cos((a[0] + b[0]) * r / 2), y = (b[0] - a[0]) * r;
  return Math.hypot(x, y) * 6371000;
}
const drive = {
  path: [], stops: [], on: false, at: null, i: 0, parkedUntil: 0, km: 0,
  load(path, stops) {
    const fresh = !this.on;
    this.path = path; this.stops = stops.map((s) => ({ ...s, done: false }));
    if (fresh) { this.i = 0; this.at = path[0] || null; this.km = 0; }
    else if (path.length) {   // a new route or an added stop while driving: carry on from the nearest point
      let best = 0;
      path.forEach((q, k) => { if (metres(this.at, q) < metres(this.at, path[best])) best = k; });
      this.i = best;
    }
    $("drive").disabled = path.length < 2;
  },
  toggle() {
    this.on = !this.on && this.path.length > 1;
    if (this.on && !this.at) this.at = this.path[0];
    $("drive").textContent = this.on ? "Stop driving" : "Drive along route";
  },
  tick(seconds) {                 // move along the path; returns the speed to report
    if (!this.on) return null;
    if (Date.now() < this.parkedUntil) return 0;
    let left = Number($("speed").value) / 3.6 * seconds * FAST_FORWARD;
    while (left > 0 && this.i < this.path.length - 1) {
      const next = this.path[this.i + 1], d = metres(this.at, next);
      if (d <= left) { left -= d; this.km += d / 1000; this.at = next; this.i += 1; }
      else { const f = left / d; this.at = [this.at[0] + (next[0] - this.at[0]) * f, this.at[1] + (next[1] - this.at[1]) * f]; this.km += left / 1000; left = 0; }
      const stop = this.stops.find((s) => !s.done && metres(this.at, [s.lat, s.lng]) < AT_STOP_M);
      if (stop) {
        stop.done = true; this.parkedUntil = Date.now() + STOP_PAUSE_S * 1000;
        say("sys", `Parked at ${esc(stop.label)} for ${STOP_PAUSE_S / 60} min`); return 0;
      }
    }
    if (this.i >= this.path.length - 1) { say("sys", "Arrived."); this.toggle(); return 0; }
    return Number($("speed").value);
  },
};
$("drive").onclick = () => drive.toggle();

// ---- location (sent every 2 s, like the phone) ---------------------------------------
let gps = null;
function position() {
  if (drive.on && drive.at) return { lat: drive.at[0], lng: drive.at[1], speed: drive.speed ?? 0 };
  const v = $("place").value, speed = Number($("speed").value);
  if (v !== "gps") { const [lat, lng] = v.split(",").map(Number); return { lat, lng, speed }; }
  return gps && { lat: gps.latitude, lng: gps.longitude, speed: gps.speed != null ? gps.speed * 3.6 : speed };
}
function sendContext() {
  if (drive.on) drive.speed = drive.tick(2);
  const p = position();
  $("where").textContent = p ? `Sending ${p.lat.toFixed(4)}, ${p.lng.toFixed(4)} at ${Math.round(p.speed)} km/h`
    + (drive.on ? ` · driven ${drive.km.toFixed(1)} km` : "") : "Waiting for this device's location…";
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
function listen(followUp = false) {   // followUp: heard after Sam spoke, without "Hey Sam"; the server judges it
  state = "streaming"; endpoint.reset(); send({ type: "event.wake", follow_up: followUp });
}

async function pump() {
  if (pumping) return;
  pumping = true;
  while (frames.length) {
    const frame = frames.shift();
    if (muted) {                                 // nothing heard; a request half-said when muted is closed
      if (state === "streaming") send({ type: "audio.end" });
      state = "idle"; preRoll = []; bargeRoll = []; overhear?.reset();
      continue;
    }
    const heard = await wake.offer(frame);       // fed every frame, like the phone
    const speech = await vad.prob(frame);
    if (enroller) { enroller.feed(frame, speech); continue; }   // teaching Sam your voice: nothing else listens
    $("score").style.transform = `scaleX(${Math.min(1, wake.lastScore)})`;
    const busy = player.busy(), samJustStopped = wasBusy && !busy;
    showWakeInfo(busy);
    noteNearMiss(heard, busy);
    wasBusy = busy;
    if (!busy) bargeRoll = [];                     // only speech over Sam counts
    if (state !== "streaming") {
      if (heard && (!busy || wake.lastScore >= BARGE_IN_SCORE)) {
        bargeRoll = []; bargePending = false; clearTimeout(bargeTimer);
        if (busy) { player.stop(); say("sys", "Interrupted Sam"); }
        overhear?.reset();                               // "Hey Sam" wins over a line being overheard
        listen(); player.earcon(); say("you", "<em>Hey Sam…</em>");
      } else if (busy) {
        state = "idle"; overhear?.reset();               // never overhear Sam's own voice
        if (mode !== "date") {
          bargeRoll.push({ frame, voiced: speech >= BARGE_SPEECH });
          if (bargeRoll.length > BARGE_WINDOW) bargeRoll.shift();
          if (!bargePending && bargeRoll.filter((b) => b.voiced).length >= BARGE_FRAMES) {   // talking over Sam
            // listen without pausing yet: a "haan" lets him carry on; the server decides (barge.verdict)
            bargePending = true; bargePaused = false; bargeVoicedMs = 0;
            state = "streaming"; endpoint.reset(); endpoint.silenceMsToEnd = BARGE_SILENCE_MS; send({ type: "event.barge" });
            for (const b of bargeRoll) { endpoint.feed(b.voiced ? SPEECH : 0); ws?.readyState === 1 && ws.send(b.frame.buffer.slice(0)); }
            bargeRoll = [];
          }
        }
      } else if (samJustStopped) {
        state = "follow_up"; followUpMs = 0; preRoll = [];
        followUpLimit = stoppedByUser ? AFTER_STOP_MS : FOLLOW_UP_MS; stoppedByUser = false;
      } else if (state === "follow_up") {
        followUpMs += FRAME_MS;
        if (speech >= SPEECH) preRoll.push(frame); else preRoll = [];
        if (preRoll.length >= SPEECH_FRAMES) {           // nothing is sent until the user speaks
          listen(true); say("you", "<em>(follow-up)</em>");
          for (const f of preRoll) { endpoint.feed(SPEECH); ws?.readyState === 1 && ws.send(f.buffer.slice(0)); }
          preRoll = [];
        } else if (followUpMs >= followUpLimit) state = "idle";
      } else if (overhear && mode !== "simple") {
        const line = overhear.feed(frame, speech);
        if (line) judgeLine(line);
      }
    } else {
      const r = endpoint.feed(speech);
      if (bargePending && !bargePaused && speech >= SPEECH && (bargeVoicedMs += FRAME_MS) >= BARGE_PAUSE_MS) {
        player.pause(); bargePaused = true; say("you", "<em>(over Sam)</em>");   // they mean it: hold Sam
      }
      if (holding && !endpoint.heard) {                // waiting for the rest: silence isn't sent (no Prisma call)
        holdBuf.push(frame); if (holdBuf.length > 10) holdBuf.shift();
      } else if (ws?.readyState === 1) {
        for (const f of holdBuf) ws.send(f.buffer.slice(0));
        holdBuf = []; ws.send(frame.buffer.slice(0));
      }
      if (r !== "continue") {
        send({ type: "audio.end" }); state = "idle"; endpoint.silenceMsToEnd = 1000; endpoint.noSpeechTimeoutMs = 6000;
        const held = holding; holding = false; holdBuf = [];
        if (bargePending) bargeTimer = setTimeout(() => settleBarge("resume"), BARGE_VERDICT_MS);
        if (r === "no_speech" && !held) say("sys", "Didn't hear a question.");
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

function settleBarge(verdict) {
  if (!bargePending) return;
  bargePending = false; clearTimeout(bargeTimer);
  if (verdict === "resume") { if (bargePaused) { player.resume(); say("sys", "(just a “haan”: Sam carries on)"); } }
  else if (verdict === "stop") { stoppedByUser = true; player.stop(); say("sys", "Stopped: go on, no “Hey Sam” needed"); }
  else { player.stop(); say("sys", "Interrupted Sam"); }   // "replace": the new request is answered next
}

// a "Hey Sam" that scored but didn't fire goes in the log, so a miss can be told from not being heard at all
function noteNearMiss(heard, busy) {
  if (heard || state === "streaming") { almost = 0; return; }
  if (wake.lastScore >= ALMOST) { almost = Math.max(almost, wake.lastScore); return; }
  if (almost && wake.lastScore < ALMOST / 2) {
    say("sys", `Almost “Hey Sam”: scored ${almost.toFixed(2)}, needs ${busy ? BARGE_IN_SCORE : wake.threshold}`);
    almost = 0;
  }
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
  wanted = false; state = "idle"; route = null; if (drive.on) drive.toggle(); drive.load([], []); ws?.close(); $("start").textContent = "Start trip"; showState();
}
try { $("token").value = localStorage.getItem("sam.token") || ""; } catch {}
setMode("simple");
showMap();
document.querySelectorAll("[data-mode]").forEach((b) => (b.onclick = () => (wanted ? send({ type: "mode.set", mode: b.dataset.mode }) : setMode(b.dataset.mode))));
$("teach").onclick = () => {
  if (enroller) { enroller = null; say("sys", "Stopped teaching."); showState(); return; }
  say("sys", `Say “Hey Sam” ${ENROLL_CLIPS} times, pausing after each, the way you'd say it in the car. Then a few look-alikes, then talk normally for ${TALK_S} s.`);
  enroller = new Enroller();
};
function phoneAction(m) {
  const two = (n) => String(n).padStart(2, "0");
  if (m.action === "alarm") return `alarm at ${two(m.hour)}:${two(m.minute)} ${m.text ? `“${m.text}”` : ""}`;
  if (m.action === "timer") return `timer for ${Math.round(m.seconds / 60)} min ${m.text ? `“${m.text}”` : ""}`;
  if (m.action === "calendar") return `calendar: “${m.text}” at ${m.start.replace("T", " ")} for ${m.minutes} min`;
  const q = encodeURIComponent(m.query || "");
  if (m.action === "call") return `call ${m.who} (the phone dials it from its contacts)`;
  if (m.action === "play") return `Spotify: play “${m.query}” <a href="https://open.spotify.com/search/${q}" target="_blank">open</a>`;
  if (["pause", "resume", "next", "previous"].includes(m.action)) return `music: ${m.action}`;
  if (m.action === "open_link") return `<a href="${m.url}" target="_blank">${m.text}</a> (a notification on the phone)`;
  return `note: “${m.text}”`;
}
$("song").onsubmit = (e) => {
  e.preventDefault();
  const title = $("songTitle").value.trim();
  if (!wanted) return;
  send({ type: "now_playing", title, artist: $("songArtist").value.trim(), app: title ? "test page" : "", playing: !!title });
  say("sys", title ? `Playing “${esc(title)}”` : "Music stopped");
};
$("say").onsubmit = (e) => {
  e.preventDefault();
  const text = $("typed").value.trim();
  if (!text || !wanted) return;
  send({ type: "debug.text", text }); say("you", esc(text)); $("typed").value = "";
};
// the mic is off for Sam: no "Hey Sam", no follow-up, nothing overheard; Sam can still speak
$("mute").onclick = () => {
  muted = !muted;
  $("mute").textContent = muted ? "Unmute" : "Mute";
  say("sys", muted ? "Muted: Sam isn't listening" : "Mic on");
  showState();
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
      wake = new WakeDetector(async (chunk) => {
        const base = await pipeline.process(chunk);
        return personal ? personal.score(base, pipeline.features) : base;
      });
      vad = await SileroVad.load(ort, "vad/silero_vad.onnx");
      await startMic();
    }
    await loadPersonal();
    $("teach").disabled = false;
    wanted = true; connectedThisTrip = false; connect();
    if (mode !== "simple") startOverhearing();
    $("start").textContent = "End trip";
  } catch (err) {
    say("sys", `Couldn't start: ${esc(String(err))}`);
  }
  $("start").disabled = false; showState();
};
