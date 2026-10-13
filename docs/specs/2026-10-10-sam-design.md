# Sam — design spec

**Date:** 2026-10-10
**Status:** Draft for review
**Owner:** Rajvansh Malhotra (solo entry, Gnani Great Indian AI Internship Challenge)

---

## 1. What Sam is

Sam is a voice-first AI co-passenger for cars — a "third person in the car" who talks over the car's
Bluetooth audio, follows the journey, remembers the people in it, and knows when to stay quiet.
It is a phone app; nothing is installed in the vehicle.

- **Who it's for:** every car, from a Maruti to a Mercedes. Cars with only a Bluetooth stereo get an
  assistant they never had; cars with CarPlay / Android Auto get one that understands Indian
  languages, does things in parallel, and acts in the real world.
- **Wake phrase:** "Hey Sam". Chosen to be easy to say in every Indian language.
- **Why it wins:** Gnani's speech stack (Prisma STT, Timbre TTS) for Indian accents and
  languages, Gnani's Evon LLM for the brain, proactive-but-quiet behaviour, real-world actions
  (stops, family calls, hotel comparison) — all hands-free.

### Challenge constraints (from the official page)
- Final submission: **2026-11-10, no extensions.** We submit by **2026-11-09**.
- Must genuinely use Gnani models: **Prisma** (STT), **Timbre** (TTS, beta), **Evon v3.3** (30B
  reasoning LLM). Sam uses Gnani for all speech and all LLM reasoning.
- Submit: demo/video, written explanation, list of Gnani models/APIs used, LinkedIn or X post
  links (tag Gnani AI, `#GnaniAI`, `#GreatIndianAIInternshipChallenge`).
- Judged on social engagement, submission quality, and genuine use of Gnani tech.
- No purchased engagement and no misleading demonstrations: every staged crash is labelled
  **"simulated crash"** on screen.

### Success criteria
1. All five sub-projects (§11) work end-to-end on real drives and pass the road-validation bar (§10).
2. Typical (median) time from end of user speech to first Sam audio is under ~1 s.
3. Demo videos show each feature working for real, with Gnani tech named on screen.

## 2. Scope

**In:** Android phone app (Kotlin) + Python server; cars only; Bluetooth or Android Auto / CarPlay
audio routing; Hindi, English, Hinglish first, plus Kannada / Marathi where Timbre supports them.
v1 listens through the phone's own mic (dash-mounted) and speaks through the car speakers; the car's
Bluetooth hands-free mic is a later option because it puts the car into call mode and mutes music.

**Out (v1):** two-wheelers / bike mode; iOS; Android Auto / CarPlay screen tiles; any payment
handled by Sam; vehicle data (OBD); avatar or screen UI while moving.

## 3. Modes

Ambient listening is **off by default**. The driver picks a mode per trip (by voice or in the app).

| Mode | Listening | Speaking |
|---|---|---|
| **Simple** | Wake phrase only | Answers when asked, plus safety alerts |
| **Trip** | Wake phrase + trigger phrases | Answers, proactive stops and suggestions, light commentary |
| **Date** | Wake phrase + trigger phrases (preference capture) | Near-silent: no proactive chatter or commentary; private ideas held for later |

Guardian (§6.4) and Safety (§6.5) are active in every mode.

## 4. Architecture

```
 PHONE APP (Kotlin)                            SERVER (Python, FastAPI, stateless)
 ┌────────────────────────────┐  WebSocket    ┌─────────────────────────────────────────┐
 │ Audio in/out (BT / AA / CP)│◀────────────▶ │ Prisma STT → Evon LLM + tools → Timbre  │
 │ On-device gate (wake +     │   one per     │ tools: places, memory, route,           │
 │   trigger phrases, VAD)    │   trip        │        concierge, telephony             │
 │ Guardian (timing, fatigue) │               └───────────────────┬─────────────────────┘
 │ Safety (crash detector)    │                                   │
 │ Sensors, calendar, contacts│                           ┌───────▼────────┐
 │ Route corridor cache       │                           │   Postgres     │
 │ Offline phrase clips       │                           │ (India region) │
 └────────────────────────────┘                           └────────────────┘
```

Principles:
- **One voice.** Only Sam speaks. Navigator, Memory, Concierge are tool functions the LLM calls
  (in parallel when needed), not separate agents. Concierge's phone call to a business (optional,
  §6.6) is the only second conversation.
- **Guardian lives on the phone.** It owns all sensor-driven decisions and works offline. The
  server tags every utterance with `priority` and `expires`; the phone decides when, or whether,
  to play it.
- **Stateless server.** Trip context is rebuilt from Postgres on each connect. v1 runs one instance;
  scaling is adding instances behind a load balancer, no redesign.
- **Never block the voice.** Slow tools return later as new utterances; Sam fills with a short
  acknowledgement ("dekhta hoon…") rather than silence.
- **Gnani behind adapters.** `SttAdapter`, `LlmAdapter`, `TtsAdapter` interfaces; stand-in
  implementations until keys arrive, then Gnani implementations. No Gnani API detail is assumed
  before reading their docs.

### 4.1 Phone ↔ server protocol (WebSocket, JSON control + binary audio)

Phone → server:
- `trip.start {mode, destination?}` / `trip.end`
- `audio.chunk` (binary, 16 kHz mono PCM) — only after a wake or trigger event
- `event.wake` / `event.trigger {phrase, buffered_audio}` (rolling ~15 s buffer)
- `context {lat, lng, speed_kmh, heading, is_parked}` — every ~2 s (Guardian adds turn data in sub-project 3)
- `mode.set {mode}`; `debug.text {text}` (dev only: typed input instead of speech)

Server → phone:
- `utterance {id, priority: safety|answer|suggestion|commentary, expires_at, expires_at_location?, audio_stream}`
- `navigate {destination, waypoints}` (opens Google Maps; later sub-projects add `open_url_when_parked`, `place_call`, `send_sms`)
- `memory.saved {summary}` (for the in-app memory list; never spoken in Date mode)

## 5. Listening pipeline

1. **On-device gate (always on during a trip; free, private).** Voice-activity detection plus
   keyword spotting for "Hey Sam" and, in Trip / Date mode, trigger phrases:
   - Preferences: "I really like…", "mujhe … pasand hai", "I love…", "we should try…"
   - Wants: "bhook lagi hai", "let's stop at…", "chalo … chalte hain", "coffee peete hain"
   - Occasions: "birthday", "anniversary", "next week…"

   Nothing leaves the phone until the gate fires. The gate only *detects*; all transcription is Prisma.
2. **Understand (server).** Buffered audio (last ~15 s + following speech until silence) → Prisma →
   Evon classifies: `act_now` (e.g. add a stop), `remember` (preference / occasion), or `ignore`;
   and attributes the speaker to a known passenger where possible.
3. **Act or remember.** Most triggers end in a silent memory write. Memory is surfaced later at the
   right moment (e.g. anniversary from calendar + florist on route → "Tulips?").
4. **Surprise holding.** Facts flagged `private` (gift ideas, surprises) are never spoken while that
   person is in the car; they are delivered when the driver is alone or as a phone notification.

## 6. Components

### 6.1 Sam (the voice)
- Persona: warm, brief, Hinglish by default; switches to the speaker's language.
- Every turn the LLM gets: system persona, mode, trip context, passenger snapshot from Memory,
  and the route corridor summary.
- Replies stream: Prisma partial → Evon tokens → Timbre audio, sentence by sentence.
- **Latency plan for a reasoning LLM:** if Evon's time-to-first-token is too slow for chat (measured
  in the timing test), Sam plays an instant short acknowledgement (pre-generated Timbre clip) while
  Evon reasons, then speaks the answer.

### 6.2 Navigator
- **Not a maps app.** Google Maps keeps doing turn-by-turn directions. Sam is the entry point for the
  destination: "Hey Sam, Hubli chalna hai" → Navigator computes the route via a routing API and
  launches Google Maps navigation to the same destination (Android intent with waypoints).
- Keeps a **route corridor cache** (computed on the server for answers; copied to the phone for offline
  answers when the offline phrase clips land): places within the next ~50 km (fuel, food, washrooms,
  cafés, tolls, ghat sections, opening hours), refreshed as the car moves.
- Answers road questions from the cache ("next clean washroom?" → "6 km, HP pump, left side").
- **Adding a stop** (from a request or a proactive suggestion) relaunches Google Maps with the
  waypoint, only after the driver confirms.
- Turn awareness for Guardian comes from Sam's own copy of the route plus gyroscope data.

### 6.3 Memory
Postgres tables:

| Table | Key fields |
|---|---|
| `users` | id, name, language, home city, settings |
| `people` | id, user_id, name, relation, language, `consent_at`, `is_minor`, `parental_consent_at` |
| `facts` | id, person_id, kind (`like`/`dislike`/`want`/`habit`), text, `private`, source_trip_id, created_at |
| `occasions` | id, person_id, type (birthday/anniversary/other), date, source (calendar/voice) |
| `emergency_contacts` | id, user_id, name, phone, language, `consent_verified_at`, blood group (user's, encrypted) |
| `trips` | id, user_id, mode, started_at, ended_at, passengers |
| `consent_log` | id, person_id, purpose, granted_at, revoked_at, method (voice/app) |

- **Who's in the car:** v1 asks at trip start ("Aaj kaun kaun hai?"); voice-based speaker ID is not
  in scope.
- **Calendar and contacts:** read from the phone (Android Calendar Provider + contact birthdays),
  synced into `occasions`.
- **Commands:** "Sam, forget that" deletes the last captured fact; "Sam, what do you know about me?"
  reads back; delete-all and export in the app.

### 6.4 Guardian (on the phone)
Owns *when* Sam may speak. Every utterance passes its gate: **play now**, **hold**, or **drop**.

Initial rules (tuned during road testing):
- `safety`: always plays immediately.
- `answer` (to a direct question): held during a turn (next turn < 150 m, or yaw rate above
  threshold) and played right after.
- `suggestion`: suppressed above 90 km/h, during turns, and within 60 s of the last utterance;
  dropped once `expires_at` or `expires_at_location` passes (e.g. the café is behind us).
- `commentary`: only on calm stretches (see below); lowest priority.

**Light contextual commentary (Trip mode only).** On calm stretches — straight road, steady speed
under 90 km/h, no utterance in the last ~10 min, no conversation detected in the car — Sam may
offer one short line about the place ("Dharwad pedha yahin ka famous hai — rukna hai?"). At most
once every ~20–30 min; never in Simple or Date mode; never while passengers are talking.

**Fatigue:** break nudge after ~2–2.5 h of continuous driving, phrased as a concrete stop from the
corridor ("chai stop 4 km mein, left side"). Night driving (22:00–05:00) shortens the interval.

### 6.5 Safety (crash check)
Trigger only when **all** hold:
1. Sharp impact on the accelerometer, **and**
2. Speed drops from above ~20 km/h to ~0 within seconds, **and**
3. No meaningful movement afterwards, **and**
4. The 20-second voice check ("Aap theek ho? 'Main theek hoon' boliye") goes unanswered.

- **Any sign of life cancels:** a voice reply, a tap on the screen, a Bluetooth / steering media
  button press, or the phone being unlocked.
- Speed breakers, potholes, and dropped phones must not trigger it (validated in §10).
- Escalation: (a) call pre-registered, consenting family contacts and speak a Timbre message **in
  their language** with location, plus SMS with a maps link; (b) **bystander mode**: loud
  local-language announcement on the phone speaker ("108 call kijiye, blood group B+, family ko
  bata diya hai"). **112** is called only on escalation or when the user asks.
- Works offline: the voice check and bystander lines are pre-generated Timbre clips on the phone;
  SMS and calls use the cellular network, not data.
- Always described as an **extra safety layer, never a guarantee.**

### 6.6 Concierge
- **Sam never handles payment.** For hotels, Sam compares prices from **legitimate sources**
  (affiliate / partner APIs; no scraping of sites whose terms forbid it), names the best option,
  and opens the trusted booking page **only once the car is parked**. The user taps Pay.
- Optional: for small lodges and dhabas not online, Sam places a transactional call (always
  identifies itself as an AI; never personal calls) and reports back.

## 7. Gnani integration

| Need | Gnani model | Notes |
|---|---|---|
| Speech → text | **Prisma** | Streaming; Indian accents, car noise |
| Reasoning, tool use, classification | **Evon v3.3** (30B, reasoning) | Tool calling support unknown — see below |
| Text → speech | **Timbre** (beta) | Streaming; Hindi, Hinglish, Kannada, Marathi; also pre-generates offline clips |

- **Tool calling:** if Evon supports native tool calls, use them. If not, Evon returns a small
  structured JSON (`{intent, args}`) and our code dispatches. The `LlmAdapter` hides which path is in use.
- **Decided (2026-10-12): Gnani speech API (`api.vachana.ai`, one key for both).**
  - Prisma v2.5 REST on the whole utterance (≤ 59 s), `en-IN`: it accepts Hindi–English mixed
    speech and writes Latin script, matching the persona. Measured ~0.3 s per utterance, so streaming
    partials (WebSocket) are not worth their complexity yet.
  - Timbre v2.5 over SSE, raw 24 kHz PCM, voice **Falak** (`hi-en`), picked by ear (2026-10-13). Configurable.
  - **Spelling decides pronunciation.** Evon writes Hindi words in Devanagari and English words in Latin
    letters. Measured by synthesizing and re-transcribing: Latin "the" (थे) came back as "था"; the mixed-script
    sentence came back word-perfect. Two worked example turns precede every conversation to hold this.
- **End of speech (2026-10-13): Silero VAD v5** (MIT, 2.3 MB, same ONNX Runtime) replaces the energy
  threshold on phone and browser: a turn ends after 1 s of silence (hysteresis 0.5 / 0.35), 6 s with no
  speech, 20 s max. Both ports match the official wrapper on the golden clip.
  - **Budget:** our Gnani credit is small. Every call goes through a per-day call cap
    (`SAM_GNANI_DAILY_CALL_LIMIT`, default 150) with a usage log (`server/var/gnani_usage.jsonl`);
    STT skips utterances under 0.4 s or digitally silent; TTS replays any line it has already
    synthesized from a disk cache (`server/var/tts_cache`). Unit tests never call Gnani; the one live
    test costs 2 calls and runs only with `-m live`.
- **First task once keys arrive:** a timing test measuring Prisma final-transcript latency, Evon
  time-to-first-token and tokens/s, and Timbre time-to-first-audio on real Hinglish turns.

## 8. Tech stack

| Layer | Choice |
|---|---|
| Phone app | Android, Kotlin, foreground service |
| Server | Python, FastAPI, WebSockets, asyncio |
| Database | Postgres (India region) |
| Speech / LLM | Gnani Prisma, Evon v3.3, Timbre |

**Provider decisions deferred to the sub-project that needs them** (each decided with the user
before implementation, recommendation in brackets):
- On-device wake word / keyword spotting engine — sub-project 1. **Decided (2026-10-11):**
  openWakeWord with a custom "Hey Sam" model trained on the HPC (synthetic voices, road-noise
  augmentation, Hindi/English near-miss negatives), run on the phone via ONNX Runtime. Porcupine
  was dropped: its free tier now requires a company email. Trigger phrases (sub-project 3) may use
  the same engine or open-vocabulary keyword spotting (sherpa-onnx). The custom model is trained on
  research datasets: fine for the challenge, retrain on licensed audio before any commercial release.
- Places + routing API — sub-project 1 [one of Google Places/Routes, Ola Maps, Mappls; pick on India
  coverage and free tier].
- Telephony for family calls and optional Concierge calls — sub-project 4 [a cloud telephony
  provider whose trial allows calls to verified numbers].
- Hotel price source — sub-project 5 [an affiliate/partner API we can actually get access to].
- Hosting (India region) — sub-project 1.

## 9. Compliance (IT Act 2000 + SPDI Rules, DPDP Act 2023, GDPR)

Not legal advice; get a legal review before any public launch. Requirements Sam is built to:

- **Notice and consent (DPDP §5–6, GDPR Art. 6–7):** clear, per-purpose consent from the user and
  from **every passenger who gets a profile**; passengers are told when Trip / Date mode is on.
  Silent capture of a partner's preferences is allowed only after that person has agreed once to
  "remember what I like" — the surprise is in when Sam uses it, not in hiding that it collects.
- **Children:** under-18s are never profiled without verifiable parental consent (DPDP §9).
- **Minimisation and purpose limitation:** no raw audio is stored, only extracted facts; GPS traces
  auto-delete after 30 days; data used only for the stated purposes.
- **Rights:** access ("what do you know about me?"), correction, erasure ("forget that", delete
  all), export (GDPR portability), withdraw consent at any time; a named grievance contact in the app.
- **Security (IT Act §43A, SPDI Rules):** TLS everywhere; sensitive data (blood group, health) encrypted
  at rest; access logging.
- **Breaches:** notify the Data Protection Board and affected users (DPDP); 72-hour supervisory
  notification for any EU users (GDPR Art. 33).
- **Location of data:** stored in India.
- **Emergencies:** processing for a medical emergency is a legitimate use without fresh consent
  (DPDP §7); family contacts still pre-register and consent to being called.
- **AI disclosure:** every outbound call states that it is an AI.

- **Data minimisation, as built (2026-10-13).** Sam keeps only what a co-passenger needs for trips.
  - *Memory (Mem0, self-hosted):* the extractor keeps only trip facts (food and drink preferences, diet,
    break habits, travel companions' travel needs, frequent destinations by name, dates the user asks
    Sam to remember). A fixed check deletes any extracted fact about age, looks, trivia, money, cards,
    bank, IDs, contact details or passwords, and filters recall again. Exchanges containing sensitive
    data are never sent to the extractor. Facts expire after a year; Mem0's change history stays in RAM;
    telemetry is off. The user can ask what Sam remembers and erase one fact or everything.
  - *No conversation logs.* Audio is never stored; transcripts live only in the turn's memory.
  - *Trip-event log:* only trip events (started/ended, destination set, reminder fired, safety alert),
    user id as a keyed fingerprint, each line HMAC-chained to the previous one so any edit, deletion,
    reordering or forgery is detected (`python -m sam.triplog`). Kept 90 days. Key held outside the data.

## 10. Error handling and testing

### Error handling
- **No network:** offline Timbre clips (numbers, directions, place types, all safety lines); route
  answers from the corridor cache; open-ended chat says once that it's offline.
- **Gnani slow or failing:** short timeouts → filler line → one retry → brief "abhi nahi ho paaya".
  Never more than ~2 s of silence after a question.
- **False wake:** if nothing meaningful follows "Hey Sam", stay silent.
- **Bluetooth drop:** pause and resume on reconnect; safety alerts fall back to the phone speaker.
- **Background kill:** foreground service with persistent notification; one-time battery-optimisation
  exemption prompt.
- **Malformed LLM output:** validate structured output against its schema; on failure, retry once,
  then answer without the tool.

### Testing
- **Unit tests, written first,** for all decision logic: Guardian gate, commentary conditions,
  trigger matcher, crash-detector state machine, suggestion expiry, consent and minor rules, modes.
- **Replay tests:** recorded sensor traces (turns, speed breakers, phone drops, simulated crash) and
  Hinglish audio clips replayed through the pipeline for repeatable results.
- **Latency logging** on every turn, by stage.

### Road validation (pass bar, Oct 22–25)
| Check | Target |
|---|---|
| Median end-of-speech → first audio | < ~1 s |
| False wakes | ≤ 1 per hour of normal Hinglish conversation + music |
| Speech during turns / above 90 km/h (non-safety) | none |
| False crash triggers | zero across ~50 speed breakers/potholes + 20 phone drops |
| Family call | real Timbre-voiced call to a verified number, correct language |

## 11. Build order and timeline

Each sub-project gets its own plan and is done only when it works end-to-end against this spec with
passing tests. Anything not working by its date is cut from the demo, not rushed.

| By | Sub-project | Done when |
|---|---|---|
| Oct 11 | 0. Setup | Repo, adapters with stand-ins, WebSocket skeleton; timing test as soon as keys land |
| Oct 13 | 1. Voice core + Navigator + Modes | "Hey Sam, how far's the next petrol pump?" answered over the car speakers in < ~1 s with the screen off; destination → Google Maps; modes switch features |
| Oct 15 | 2. Listening + Memory + Calendar + Consent | Passenger consents once; "I really like tulips" saved silently; calendar birthday becomes a suggestion; "Sam, forget that" works |
| Oct 17 | 3. Guardian + proactive stops + commentary | Silent in turns and at speed; "coffee in 8 km, add it?" adds a waypoint on yes; break nudge; light commentary on calm stretches |
| Oct 19 | 4. Safety | Simulated crash → voice check → family call in their language + SMS → bystander mode; zero false triggers in replay tests |
| Oct 21 | 5. Concierge | Hotel comparison → cheapest trusted booking page opens when parked |
| Oct 22–25 | Road testing and polish | §10 road validation passes |
| Oct 26 → Nov 9 | 6. Launch campaign (own spec) | Teaser → per-feature short demos → full demo ~Nov 7 → submit by Nov 9 |

## 12. Risks and open questions
- **Evon latency** (reasoning model) may miss the ~1 s target → instant-acknowledgement strategy (§6.1).
- **Evon tool calling** unknown → JSON fallback (§7).
- **Gnani key timing** — everything real depends on it; stand-ins keep work moving.
- **Keyword spotting for Hinglish trigger phrases** on-device may miss phrasings → measured in
  sub-project 2; the fallback is VAD-gated streaming to Prisma in Trip / Date mode, if cost allows.
- **"Hey Sam" false wakes** from Hindi words starting with "sam" (samajh, samay, saamne) and from
  people named Sam / Sameer → wake-phrase pause rule + false-wake test.
- **Places / hotel / telephony access** for a student account → chosen per sub-project with fallbacks.
- **Engagement counting:** confirm whether Gnani counts engagement across all post links or only
  nominated ones (decided in the launch-campaign spec).

## 13. Backlog (after the five sub-projects, if time allows)
- "Reached safely" and live ETA SMS to family.
- Read incoming messages aloud and reply by voice in Hinglish.
- Translator at stops ("Kannada mein chai kaise maangu?").
- End-of-trip recap that feeds Memory.
