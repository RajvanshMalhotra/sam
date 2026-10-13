# Private, observant Sam — design

**Status:** draft for review (2026-10-13). Extends `2026-10-10-sam-design.md`; where they differ, this wins.
**Goal:** Sam remembers, learns and notices like a good friend in the car, while the person's data stays on
their phone, encrypted, and the server keeps nothing.

## 1. Principles

1. **Phone owns the person's data.** Memories, lessons, routines, places and moments live on the phone,
   encrypted. The server is stateless: it decrypts one request, answers, forgets.
2. **Keep only what trips need.** The trip-only rules already built (`TRIP_ONLY`, `keep_fact`, sensitive
   filter, expiry) run on the phone before anything is stored.
3. **Nobody in between can read.** Every phone↔server message is encrypted by the app itself; tunnels and
   proxies (today Cloudflare) carry ciphertext only.
4. **Sam never writes code.** It learns by storing lessons and by composing its existing, tested tools.
5. **Ask before acting, then earn trust.** A new proactive behaviour asks first; after repeated yeses it
   becomes a routine Sam just does (and says it did). Two noes and it stops offering.

## 2. Where data lives

| Data | Where | Backed up |
|---|---|---|
| Memories (trip facts), lessons, routines, saved places, people, settings | Phone, encrypted (Android Keystore key) | Android Auto Backup to the user's Google Drive, end-to-end encrypted with the screen lock; restores on a new phone |
| Cache: Timbre clips, route corridor, search results | Phone, capped (~50 MB, oldest first) | Never (re-fetchable) |
| Trip moments (audio), trip reels | Phone for recent trips | Opt-in archive to Google Drive `appDataFolder`, encrypted on the phone first, uploaded on Wi-Fi + charging, streamed back on request |
| Conversation | Nowhere: transcripts exist only during a turn; audio never stored | — |
| Trip-event log (no content) | Server, HMAC-chained, 90 days | — |

## 3. Transport: app-layer encryption

- The app ships the server's public key (X25519). Each session does an ephemeral key exchange; every
  message (text and audio frames) is sealed with AES-256-GCM (or ChaCha20-Poly1305) with sequence numbers,
  so replayed or reordered messages are rejected.
- TLS stays on the outside. Cloudflare, Wi-Fi and any proxy see only ciphertext.
- Honest limit: the server must decrypt for Evon to think. Mitigation now: no storage, no content logs.
  At launch: run Evon in an H100 confidential-computing enclave with remote attestation, so the phone can
  verify the code before sending, and even the operator cannot read requests.
- Per-device keys replace the shared access token; each device can be revoked.

## 4. Memory on the phone

- **Store:** an encrypted SQLite store on the phone.
- **Retrieval:** a small multilingual embedding model on the phone (ONNX Runtime, same engine as the
  wake word, about 30–100 MB, int8) picks the 3–5 facts relevant to this turn; they travel inside the
  encrypted request. At ~100 facts this is milliseconds; no cloud ranking service is used (Jev was
  considered: fast, but it would send every memory to a US API on every turn).
- **Learning:** after a turn the server returns *proposed* facts (Evon with the trip-only extraction
  instructions); the phone applies `keep_fact` again and stores what passes. Server-side Mem0 is retired.
- **User rights:** "kya yaad hai?" lists; "bhool jao" erases one or all, by deleting on the phone.

## 5. Lessons (learning from mistakes)

- A correction ("nahi, maine Delhi bola tha", "galat", "cancel") produces a lesson: what Sam did, what
  the user wanted, one line each. It's stored per user on the phone, and relevant lessons join the
  context like memories.
- Lessons that would help every user are flagged (no personal data) for us to review, turn into tests
  and ship. Sam never changes its global behaviour by itself (poisoning risk).

## 6. Routines (new abilities from existing tools)

- A routine is a named recipe: a list of existing tool calls with parameters, stored on the phone.
  Example "chai break": `find_places_ahead(coffee)` → offer → `add_stop` on yes → `remind_before_stop(5)`.
- Sam proposes a routine after the user has done the same steps twice; it is saved only on a yes.
- Every step is validated against the tool list and its schema; side-effect steps (adding stops,
  playing music, later calls or messages) still need the user's yes unless they approved it as automatic.

## 7. Observant Sam

- **Pickups:** a saved place (tagged by the user, or proposed after repeated stops there); arriving
  within ~100 m, stopping 30 s–5 min, then driving off means a pickup. Sam confirms who joined ("Priya aa
  gayi?"); voice recognition of passengers comes later, with consent.
- **Music app: Spotify only** (decided 2026-10-13). Playback through the Spotify App Remote SDK; the
  "together" playlist is a private Spotify playlist Sam keeps in the user's account.
- **Music together:** with the user's one-time permission the phone reads the "now playing" track from
  the music app. Tracks are associated with who was in the car, on the phone only. At a pickup Sam offers
  "tum dono wali playlist", plays it on Spotify and switches to Trip mode.
- **Passenger consent:** a passenger's pickup place and music link are about them. Sam asks them once.
- **Quiet rules:** never over navigation or safety prompts; respects the user's usual quiet hours.

## 8. Trip moments

As in memory `trip-moments-idea`: on-phone laughter detection over a ~20 s RAM buffer saves joke + laugh
as a moment; end-of-trip "top 3"; replay on request; opt-in for everyone in the car; archived per §2.

## 9. Threats and answers

| Threat | Answer |
|---|---|
| Server breach | Nothing personal stored server-side; trip log has no content and fingerprinted users |
| Tunnel / ISP / Cloudflare reading traffic | App-layer encryption (§3) |
| Stolen or lost phone | Keystore-bound encryption; screen lock required |
| Prompt injection from web pages or place names | Tool results are data, never instructions; side-effect tools need the user's yes |
| Memory poisoning by a passenger | Only trip facts; the user can review and erase; lessons are per user |
| Shared HPC account (anyone with it can read keys and processes) | Acceptable for the challenge; production moves to a dedicated India-region server |
| Third parties | Gnani (speech), Google (maps), Firecrawl (search) see only what each call needs, under their terms |

## 10. Build order

1. Deploy and test today's fixes (long questions, safety line, trip planning, reminders, trip-only memory).
2. App-layer encryption and per-device keys.
3. Phone-side memory (store, retrieval model, proposed facts); test page mirrors it in IndexedDB.
4. Lessons.
5. Routines.
6. Observant Sam: pickups and music.
7. Trip moments and the Drive archive.
8. APK slimming: drop armeabi-v7a, minimal ONNX Runtime build.

## 11. Open questions

- Drive archive needs a Google sign-in with the `drive.appdata` scope; acceptable?
