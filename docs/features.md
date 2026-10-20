# Sam: every feature

The complete catalogue (2026-10-13). For the demo picks and what to say, see `demo-features.md`.

Status:
- **Live:** works now on the test page and server.
- **Built:** coded and tested; goes live when the HPC is reachable.
- **Designed:** specified, not built. The spec is given as "spec §N" (original spec) or "v2 §N" (`specs/2026-10-13-private-observant-sam-design.md`).
- **Backlog:** after the main sub-projects, if time allows.
- **Idea:** discussed, not yet specified.

Gnani models: **Prisma** (speech to text), **Evon v3.3** (the brain), **Timbre** (text to speech).

## 1. Waking and listening

| Feature | Status |
|---|---|
| "Hey Sam" wake word: our own model, on the device, no account or cloud | Live |
| Ignores near-misses ("Hey Shyam", "hey same", "Sameer", "samay"); 0 false wakes in 10.7 h of test audio | Live |
| Shared model on Indian voices: catches 21 of 44 "Hey Sam"s (synthetic training data, mostly American voices) | Measured 14 Oct |
| "Teach Sam your voice": ~10 of your "Hey Sam"s plus 30 s of talk train a personal check; Sam wakes on the shared model (anyone) or the personal one (you) | Built (test page) |
| Near-miss wake scores shown in the page log | Built |
| Silero speech detector decides when you've finished; waits through "umm" pauses (1 s of silence ends a turn, 20 s max) | Live |
| Talking over Sam pauses him mid-word: a "haan" / "hmm" / "achha" lets him carry on, "bas karo" / "stop" ends him, anything else is the next request (Date mode: "Hey Sam" only) | Built (test page) |
| A request that stops mid-thought ("…ja raha hoon toh", "mujhe ek", "kya tum mujhe") waits 2.5 s for the rest. Word rule plus our own fine-tuned MuRIL detector (trained on ~19k Evon-written and hand-written Hinglish lines). On 80 test requests: 40/40 finished answered, 36/40 mid-thought held (word rule alone 38/31, LiveKit's turn detector 31/23, Evon 19/39); 8/9 of real transcripts before the "jahan pe" fix | Built (server; test page) |
| Requests up to 40 s; talking on before Sam has answered joins the same request | Built |
| Follow-ups without the wake word for 5 s after an answer; nothing is sent until you actually speak | Live |
| Long requests heard to the end (the timeout starts when you stop talking) | Built |
| Overhearing in Trip/Date mode without the wake word: a fixed phrase list ("pasand", "kaash", "birthday", "bhook", "washroom", "petrol"…) checked on the page's rough on-device transcript (Vosk Hindi); only a matching line's audio goes to Prisma, then Evon decides. Measured on 880 car lines: catches ~4 in 10 such lines (85 % of birthdays and anniversaries), 95 % of what's saved is right | Built (test page; phone later) |
| Date mode: overheard likes and dates saved silently; Trip mode: an overheard need ("bhook lagi hai") is answered as if asked | Built |
| Which passenger is speaking, by voice | Idea (later; needs consent) |

## 2. Understanding and answering

| Feature | Status |
|---|---|
| Hindi, English and Hinglish speech via **Prisma** | Live |
| **Evon v3.3** as the brain, self-hosted on our H100 | Live |
| Replies streamed sentence by sentence, about 190 ms to Evon's first word | Live |
| Short spoken answers (at most 2 sentences per reply), key fact first | Live |
| Hinglish in the right script (Hindi in Devanagari, English in Latin letters) so Timbre pronounces it right, plus a spelling pass that fixes stragglers | Live |
| Replies in the speaker's language (English, Hindi, others where Timbre supports them) | Live |
| Knows today's date and checks search results are current | Live |
| Shows what it heard (transcript) on the phone and test page | Live |
| Natural, rotating fillers only when really waiting ("हम्म…", "एक sec…") | Live |
| Clear failure messages ("ठीक से सुन नहीं पाया…", "जवाब आने में देर हो गई…") | Live |
| Answers from what it found when it runs out of lookups, instead of giving up | Live |
| Asks again when unclear, never parrots your words | Built |
| Real jokes on request | Built |
| Chats back without a pointless lookup when you're just reacting | Live |
| Picks the right first tool for 80 % of 96 hand-labelled Hinglish requests (Evon, as live; many misses need earlier context) | Measured 14 Oct |
| One `search` for every place: Evon says *what* (and a town, if somewhere else); where it looks follows the journey: along the route while driving, around the car when parked or arrived (Maps and Swiggy together for food), around another town when asked. Fully right on 64 unseen Hinglish requests 67% → 86–91%; your real transcripts 89%, the same as before | Built |
| Asks back when a request leaves out what kind of thing ("shaam ko kahin chalte hain" → "कुछ खाने का मन है या कहीं घूमने का?"): two fine-tuned MuRIL classifiers (~15 ms each, CPU, beside the hint) must both be sure, then Evon writes the question. Catches 33/40 open requests; asks by mistake on about 1.5% of clear ones, 0/30 real transcripts. A prompt rule, a worked example or Evon's own yes/no got 6–25% | Built |
| What Sam notices each turn: time, driving / parked for N minutes / arrived, and the song playing (from the phone's media apps) | Built (music doesn't yet change choices measurably) |
| Memories ride along with search results for Evon to choose with, never rewriting the search; picks the right result for the moment 64% (vegetarian 4–5/6, favourite chain 6/6, evening mood 0/6) | Built |
| After arriving, the old route no longer steers "paas mein" searches | Built |
| Laya (NandhaKishorM/laya) as a fast decision layer before Evon: 19–25 % on the same requests, zero-shot; not used unless fine-tuned on our labels | Measured, rejected |

## 3. Voice

| Feature | Status |
|---|---|
| **Timbre** voice: Falak (picked by ear) | Live |
| Voice cache: a line spoken once is free afterwards | Live |
| Places named in capitals read as words, not letters | Live |
| Pre-generated offline clips (acknowledgements, safety lines) | Designed (spec §6.1, §6.5) |

## 4. Personality

| Feature | Status |
|---|---|
| 83 famous lines: Bollywood, Tamil cinema (Rajinikanth), web series, TV, ads, memes, Hollywood, books | Live |
| Each line in a cast voice and speed (villain → Hemraj slowed, comic → Jalaj, romantic → Yashvi, English and Tamil voices) | Live |
| Picks the moment (traffic clears, wrong turn, crowded car, arrival…); at most one every 5 min, never repeated in a turn, never during warnings | Live |
| Light commentary about places on calm stretches in Trip mode ("Dharwad pedha yahin ka famous hai") | Designed (spec §6.4) |
| Sound-bite clips recorded by you and friends ("Whaaazzzuuup!") | Idea |
| Gnani voice cloning for meme delivery | Idea (later) |

## 5. Modes

| Feature | Status |
|---|---|
| Simple, Trip and Date modes, switched by voice, button or app | Live |
| Simple: wake word only, answers and safety | Live |
| Trip: plus proactive stops, suggestions, commentary | Designed (spec §3, §6.4) |
| Date: near-silent, captures preferences (overhearing, Built), holds surprises (Designed) | Built in part (spec §3, §5) |

## 6. Navigation and the road

| Feature | Status |
|---|---|
| "Mysuru chalo": real route, handed to Google Maps | Live |
| Places along the route (next 50 km), not just nearby: fuel, food, chai, coffee, washrooms, ATMs, hospitals, mechanics, hotels | Live |
| Distance, time, rating and "open now" (only when Google confirms) | Live |
| Distances, directions and "open" are never said unless they came from Maps or Swiggy in this conversation (with Maps down Evon had said "3 km आगे, खुला है" from a web list) | Built |
| Food by what you want ("salad", "Subway", "kuch meetha") through Swiggy at the car's location: distance from the car, open now, matching dishes; Maps if not logged in | Built (needs `scripts/swiggy_login.py` once) |
| Add a stop by voice; Maps reopens with the waypoint, only after you say yes | Live |
| Trip status ("kitna time aur?") | Live |
| Route rebuilt automatically after a reconnect | Live |
| Plan the trip in one sentence: route plus suggested breaks ("Delhi, raaste mein chai aur parathe") | Built |
| Reminders before a stop; Sam speaks up by itself ("Mannat 5 minute pehle bata dena") | Built |
| Chains and brands you name are kept in the search ("starbucks dhundo": 0/6 → 5/6) | Built |
| Reminders for every one of a chain on the way ("jab bhi Starbucks aaye, dus minute pehle bata dena"); a place Maps finds must carry the name they said | Built |
| Keeps watch for any place of a kind ("mandir aaye toh batana"): finds them on the route now and looks ahead again every 20 km, never twice for the same place; told apart from a search now 36% → 97% | Built |
| Alarms, timers, calendar events and notes on the phone's own apps ("6 baje yaad dilana", "10 minute ka timer") | Built (Android) |
| Distance-only answer without starting navigation ("Mysuru kitna door hai?") | Idea (noted fix) |
| Route corridor copied to the phone for offline answers | Designed (spec §6.2) |
| Proactive stop suggestions ("coffee 8 km mein, add karun?") | Designed (spec §6.4) |
| Break nudge after 2–2.5 h of driving; shorter at night | Designed (spec §6.4) |

## 7. Web and knowledge

| Feature | Status |
|---|---|
| Web search via Firecrawl, India-targeted news and web: cricket, weather, opening hours, news, facts | Live |
| Translator at stops ("Kannada mein chai kaise maangu?") | Backlog (spec §13) |

## 8. Safety

| Feature | Status |
|---|---|
| Sleepy driver gets a fixed, firm stop-and-rest line first, then Sam finds a place to stop | Built |
| SOS by the big red button or by voice ("SOS", "emergency", "accident ho gaya", "madad bhejo", Devanagari too); fixed phrases, never the LLM; "emergency exit kahan hai" or someone else's accident doesn't trigger it | Built |
| 10-second countdown on a full-screen SOS page (shows over the lock screen) with a big Cancel; beeps each second; Sam says what's about to happen | Built |
| SOS alert: SMS with a Google Maps link to every emergency contact, then a call to the first one on speaker (cellular, no data needed); falls back to one-tap screens if a permission is refused | Built |
| 112 never dialled automatically; a "Call 112" button on the SOS screen (Android makes it one more tap) | Built |
| Emergency contacts kept only on the phone: pick from contacts or type a number; "+91 98450-12345" matches "098450 12345" | Built |
| Emergency contacts' calls answered for you during a trip, after about two rings | Built (speaker can't be forced on Android 12+ unless the car's Bluetooth takes the call) |
| After an SOS, every incoming call answered for 30 minutes (police and ambulance call back from unknown numbers) | Built |
| Sam goes quiet and stops listening during any call, phone or WhatsApp-style, and comes back after it | Built |
| Guardian decides *when* Sam may speak: holds answers during turns, mutes suggestions above 90 km/h, drops stale ones | Designed (spec §6.4) |
| Crash check: impact + sudden stop + no movement + no answer to a 20 s voice check (will start the same SOS) | Designed (spec §6.5) |
| Any sign of life cancels it (voice, tap, steering button, unlock) | Designed (spec §6.5) |
| Family alert: a spoken message in *their* language on the SOS call | Designed (spec §6.5) |
| Cancel the SOS countdown by voice ("theek hoon", "cancel") | Idea |
| Bystander mode: loud local-language announcement ("108 call kijiye, blood group B+…") | Designed (spec §6.5) |
| "Reached safely" and live ETA SMS to family | Backlog (spec §13) |

## 9. Memory and people

| Feature | Status |
|---|---|
| Remembers only trip facts: food and drink, diet, break habits, companions' travel needs, frequent places, dates you ask it to keep | Built (server-side Mem0; moving to the phone) |
| Three locks: the extractor keeps only trip facts → a fixed check deletes anything else → sensitive talk never reaches memory | Built |
| Selective recall: the main call picks the tool without seeing memories; a search is then tailored by one short extra call that sees only memories on its topic (food, diet, stay, sights, tagged when saved), and a request that points to a memory ("pichli baar wala dhaba") asks for it with what_i_remember. Something you named is narrowed only by needs or by a favourite that sells it. Used when they should be 11% → 77%, ignored when they should be 96% (3 sets, 248 cases each) | Built |
| "Kya yaad hai mere baare mein?" lists; "ye bhool jao" or "sab bhool jao" erases | Built |
| Facts expire after a year unless still useful | Built |
| Memory lives only on your phone, encrypted; the server keeps nothing | Designed (v2 §4) |
| Tiny on-phone model picks the relevant memories for each question | Designed (v2 §4) |
| "Aaj kaun kaun hai?" at trip start | Designed (spec §6.3) |
| People, relations and consent records; under-18s only with parental consent | Designed (spec §6.3, §9) |
| Birthdays and anniversaries from the phone's calendar and contacts become timely suggestions ("Tulips?" when there's a florist on the route) | Designed (spec §5, §6.3) |
| Surprise holding: gift ideas never spoken while that person is in the car | Designed (spec §5) |
| Learns from stops it watches: two minutes at a place Sam found is remembered with nobody saying anything ("Stopped at Suraj Dhaba on the way to Delhi") | Built |
| On driving off, Sam asks once how it was ("Suraj Dhaba कैसा लगा?", Trip mode) and files the answer under that place | Built |
| Learns from what it notices rather than what it's told: suggestions turned down, routines from trip history | Idea (next) |
| End-of-trip recap that feeds memory | Backlog (spec §13) |

## 10. Learning and routines

| Feature | Status |
|---|---|
| Lessons: learns from your corrections, per user, on the phone | Designed (v2 §5) |
| Lessons useful to everyone go to us for review (Sam never changes global behaviour by itself) | Designed (v2 §5) |
| Routines: new abilities built only from existing tools ("chai break" = find, offer, add, remind) | Designed (v2 §6) |
| Asks first; after repeated yeses, does it and tells you; two noes and it stops offering | Designed (v2 §1, §6) |

## 11. Observant Sam

| Feature | Status |
|---|---|
| Spots a friend's pickup (a place it knows, plus a short stop) and confirms who joined | Designed (v2 §7) |
| Plays your Spotify playlist together and switches to Trip mode | Designed (v2 §7, Spotify only) |
| Captures the trip's funniest moments (group laughter); "top 3" at the end; replay on request | Designed (v2 §8) |
| Shareable trip reel (moments plus route map) | Idea |
| Quiet rules: never over navigation or safety prompts; respects your quiet hours | Designed (v2 §7) |

## 12. Calls, messages, concierge

| Feature | Status |
|---|---|
| Hands-free calling: "Maa ko call karo", dialled on your phone through the car | Idea (agreed direction) |
| Announces who's calling; auto-SMS "Driving hoon, call back karta hoon" from your number | Idea (agreed direction) |
| Sam's screen, the app's one icon: the phone on a mount in a car with no screen (the in-house app), or the same app on an aftermarket Android stereo. Indian road-signage design: status in big words ("Speaking as Papa"), his whole answer, places as kilometre stones to tap and go, the suit-up briefing as a green direction board, music, mute, SOS; settings (voices, connection, SOS contacts) behind the gear | Built (checked on an emulator: phone upright and sideways, 1024×600 stereo) |
| Android Auto: Sam's status and line on the car's own screen, places as pins on its map | Built, not yet tried in a car (needs Android Auto's “unknown sources”) |
| A trip plan or hotel shortlist as a WhatsApp message, with Google Maps links, for you or a contact: written in your WhatsApp, one tap on Send | Built (the hands-free Cloud API waits on Meta business verification) |
| Voice notes in Sam's voice shared to WhatsApp (one tap to send) | Idea |
| **Any voice:** Sam speaks in the voice of someone you love (Papa, Mummy, a friend, you), recorded live by them reading a consent line; switch by voice ("Papa ki awaaz mein bolo") or on the car screen; Gnani voice cloning | Built (checked live on the server 2026-10-21; phone test pending) |
| "Hey Sam, suit up": Trip mode, the route, weather there and a dhaba on the way, as a mission briefing, with a briefing panel on the car screen | Built (checked live on the server 2026-10-21) |
| Read incoming messages aloud and reply by voice | Backlog (spec §13) |
| Hotel comparison from legitimate partner sources; booking page opens only once parked; you tap Pay | Designed (spec §6.6) |
| Sam never handles payment | Designed (spec §6.6) |
| Sam calls small lodges and dhabas (says it's an AI) and reports back | Designed (spec §6.6, optional) |
| Sam talking on calls with *your* number as caller ID (internet calling) | Idea (Indian rules to check) |

## 13. Privacy and security

| Feature | Status |
|---|---|
| No audio ever stored; no conversation logs or transcripts kept | Built |
| Never asks for or keeps card numbers, bank details, OTPs, passwords or IDs | Built |
| Tamper-proof trip log: events only, user as a fingerprint, signed chain; one changed word is caught (`python -m sam.triplog`); 90 days | Built |
| Gnani usage protected: daily cap, usage log, voice cache, silent audio skipped | Live |
| Secret keys kept out of git; private settings file | Live |
| Access key never in URLs (header or browser-safe channel only) | Live |
| Messages encrypted end to end by the app; the tunnel and Cloudflare see only scrambled data | Designed (v2 §3) |
| One revocable key per device instead of a shared key | Designed (v2 §3) |
| Web pages and place names treated as information, never instructions; actions need your yes | Designed (v2 §9) |
| Evon in a locked H100 enclave the phone can verify (even we can't read requests) | Designed (v2 §3, for launch) |
| Rights: access, correction, erasure, export, withdraw consent; grievance contact | Designed (spec §9) |
| Data stored in India; GPS traces deleted after 30 days | Designed (spec §9) |
| Mem0 telemetry switched off | Built |

## 14. Storage and the app

| Feature | Status |
|---|---|
| Important data backed up by Android's own encrypted backup; restores on a new phone | Designed (v2 §2) |
| Cache capped and trimmed automatically | Designed (v2 §2) |
| Heavy data (trip moments) archived to your Google Drive, encrypted on the phone first | Designed (v2 §2) |
| Smaller app download (drop 32-bit phones, trimmed ONNX Runtime) | Designed (v2 §10) |
| Phone app: runs in the background, reconnects by itself, plays through car Bluetooth and lowers music while Sam speaks | Built (not yet tested on a phone) |
| Signed app file to share with friends | Built (older version) |

## 15. Testing and tooling

| Feature | Status |
|---|---|
| Browser test console: the same protocol and wake word as the phone, live map, transcripts, timings | Live |
| "Drive along route" on the test page: the car follows the real route at 10× speed and parks at added stops | Built |
| Public link for friends through a tunnel | Live |
| Wake word and speech detector checked number-for-number against the Python originals | Live |
| Replay harness: whole conversations through Evon and Google with no Gnani cost | Live |
| 333 server tests and 71 app tests | Live |
| Diagnostics: per-turn step logs; signal for a stuck-task dump | Live |

## Decided against (and why)

- **Jev (TypeSafe) for picking memories:** a cloud API, so every memory would leave the phone; not needed at around 100 facts.
- **Sam writing its own code:** the biggest possible backdoor, and unsafe in a moving car. Routines from existing tools instead.
- **Live-fetching original film or ad audio for memes:** copyright, unreliable and slow. Use our own recordings.
- **Supermemory cloud:** stores data on US servers. Chose self-hosted Mem0, now moving to the phone.
