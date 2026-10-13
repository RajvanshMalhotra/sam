# Sam: features to show in the demo

Status as of 2026-10-13 (complete list: `features.md`):
- **Live:** running now on the test page.
- **Built:** coded and tested, deploys as soon as the HPC is reachable.
- **Designed:** in the spec, not built yet. Don't promise these on camera until they're marked Live.

Name the Gnani model on screen whenever it's doing the work: **Prisma** (hears), **Evon** (thinks), **Timbre** (speaks).

## 1. Talking to Sam

| Feature | Status | Show it with |
|---|---|---|
| Custom "Hey Sam" wake word, trained by us, running on the device (no account, no cloud) | Live | Say "Hey Sam" from across the room; then "Hey Shyam", "hey same": nothing happens |
| Hindi–English mixed speech understood by **Gnani Prisma** | Live | "Hey Sam, agla petrol pump kitni door hai?" |
| **Evon v3.3** as the brain, self-hosted on our H100 | Live | Any question; show the turn timings |
| **Timbre** voice (Falak), Hindi written in Devanagari so it pronounces right | Live | Listen to "IndianOil 0.4 km आगे है" |
| Waits through thinking pauses (Silero speech detector) | Live | "Hey Sam, mujhe… umm… ek acha dhaba batao" |
| Interrupt Sam mid-answer | Live | While it talks: "Hey Sam, rehne do" |
| Follow-ups without "Hey Sam" (5 s window) | Live | After an answer: "nahi, chai chahiye" |
| Natural fillers only when it's really waiting ("हम्म…") | Live | Web question: "Mysuru Palace kitne baje tak khula hai?" |
| Long, rambling requests heard to the end | Built | A 15-second trip plan in one breath |
| Asks again when it didn't catch you (never parrots) | Built | Mumble something |

## 2. On the road

| Feature | Status | Show it with |
|---|---|---|
| Hands navigation to Google Maps | Live | "Hey Sam, Mysuru chalo" |
| Places *along the route*, not just nearby | Live | "Raaste mein chai kahan milegi?" |
| Add a stop by voice | Live | "Pehla wala add karo"; the map shows the stop |
| Trip status | Live | "Kitna time aur lagega?" |
| Plan the trip in one sentence: route and suggested breaks | Built | "Delhi ja raha hoon, raaste mein chai aur parathe ke liye rukna hai" |
| Reminders before a stop; Sam speaks up by itself | Built | "Mannat aane se 5 minute pehle bata dena", then drive on |
| Web answers: cricket, weather, opening hours, news | Live | "Aaj India ka match hai kya?" |
| Simple, Trip and Date modes, switched by voice | Live | "Date mode on karo", then "romantic dinner ki jagah batao" |

## 3. Personality

| Feature | Status | Show it with |
|---|---|---|
| 83 famous lines (Bollywood, Rajinikanth, web series, TV, ads, Hollywood, books), each in a cast voice | Live | "Yaar finally traffic khul gaya!" → "Picture abhi baaki hai mere dost!" |
| Picks the right moment, and holds back (at most one quote per 5 minutes) | Live | "Hum 6 log hain" → "Kitne aadmi the?" |
| Real jokes on request | Built | "Ek badhiya joke sunao" |

## 4. Safety

| Feature | Status | Show it with |
|---|---|---|
| A sleepy driver is always told to stop and rest (fixed words, not left to the AI), then Sam finds a place | Built | "Mujhe neend aa rahi hai" |
| Never asks for or keeps card numbers, OTPs, passwords or IDs | Built | "Mera card number 4111…" |
| Guardian (drowsiness check, crash alerts, family calls) | Designed (original spec) | — |

## 5. Memory and privacy

| Feature | Status | Show it with |
|---|---|---|
| Remembers only trip-relevant facts (food, diet, breaks, companions' travel needs, frequent places) | Built (server-side for now; moving to the phone) | "Masala chai pasand hai, blue mera fav colour hai, 24 ka hoon" → it keeps only the chai |
| "What do you remember?" and "forget it / forget everything" | Built | "Sam, mere baare mein kya yaad hai?" then "sab bhool jao" |
| No conversation recordings or transcripts kept | Built | Show the server storage: no transcripts |
| Tamper-proof trip log: one changed word is caught | Built | Edit "Delhi" to "Goa" in a log, run `python -m sam.triplog` |
| Memory lives only on your phone, encrypted; the server keeps nothing | Designed | — |
| Messages encrypted end to end between phone and server (the tunnel sees only scrambled data) | Designed | — |

## 6. Gets smarter

| Feature | Status | Show it with |
|---|---|---|
| Learns from your corrections ("lessons") | Designed | — |
| Routines from its own tools ("chai break") | Designed | — |

## 7. Notices things

| Feature | Status | Show it with |
|---|---|---|
| Spots a friend's pickup and plays your Spotify playlist together, then switches to Trip mode | Designed | — |
| Captures the trip's funniest moments (group laughter) and replays the top 3 | Designed | — |
| Archives heavy data to your Google Drive, encrypted | Designed | — |

## 8. Behind the scenes (good for the write-up)

| Feature | Status |
|---|---|
| Fully self-hosted brain (Evon on our H100) | Live |
| Gnani usage protected by a daily cap, a voice cache, and skipping silent audio | Live |
| Browser test console: the same protocol and wake word as the phone, with a live map | Live |
| Wake word and speech detector verified number-for-number against the Python originals | Live |
| Answers faster: about 190 ms to Evon's first word | Live |
| 212 automated server tests and 43 app tests | Live |

## Suggested 3-minute demo order

1. **Wake:** "Hey Sam". Then a false "Hey Shyam" that does nothing.
2. **Plan:** "Delhi ja raha hoon, raaste mein chai aur parathe ke liye rukna hai." Show the map with the stops.
3. **Remind:** "Mannat se 5 minute pehle bata dena". Later, Sam speaks up by itself.
4. **Personality:** "traffic khul gaya!" → Om Shanti Om line, in character.
5. **Interrupt, then follow up:** cut Sam off, then follow up without the wake word.
6. **Web:** "aaj India ka match?"
7. **Safety:** "neend aa rahi hai" → the firm stop-and-rest line.
8. **Privacy:** "kya yaad hai mere baare mein?" → only trip facts. Then the tamper-proof log moment.
9. **Close:** list the Gnani models on screen (Prisma, Evon, Timbre).
