# Context

Where Sam stands, for whoever picks this up next (a person or an agent). Product and design intent live in
`PRODUCT.md` and `DESIGN.md`; this file is the current state. Last updated 2026-11-10.

## What Sam is

A Hinglish voice co-passenger for Indian drivers, on a phone in a dashboard mount or an aftermarket Android stereo.
"Hey Sam", and he navigates, finds food and stays, plays music, calls, writes messages, keeps a shopping list, orders
groceries and handles SOS. Pitch: **your personal AI co-driver**: it hears you and it knows you.

- `server/` (Python, FastAPI, on the HPC): the session, tools, memory, speech. Evon (vLLM, `gnani-evon-v3.3-30B-A3B`)
  answers; Laya gives a tool hint; Gnani's Vachana does speech to text and text to speech.
- `android/` (Kotlin): the phone app and car screen. Release APKs are built and signed on the HPC and published to
  `server/sam/web/sam.apk` (the tester link).
- `server/evals/`: whole conversations run through the real session against Evon. This, not testing by hand, is how
  a change is checked (`cd server && uv run python evals/convo.py <label> <runs> <ids...>`, on the HPC).

## The demo (2026-11-10, before 10 pm)

| # | Say | What happens | Eval |
|---|---|---|---|
| 1 | "Sam Kesariya chalao", then "ab woh gaana chalao jo kal fort pe chala tha" | Plays in their music app; then finds the song that played at the fort yesterday and plays it | `song_from_the_fort` 3/3 |
| 2 | "Raaste mein koi achha dhaba batao" | Places along the route ahead (Maps), web and Swiggy, rated and named | `highway_dhabas` |
| 3 | "Ghar jaate hue doodh aur bread mangwa do" → "haan order kar do" | Instamart cart with their usual brands, read back with total and Home address, a usual item offered; ordered cash on delivery only after their yes | `groceries_ordered` 3/3 |
| 4 | A crash (or the SOS button) | 10 s "क्या आप ठीक हैं?", then red SOS screen: SMS with location + hospitals nearby to emergency contacts, call to the first one on speaker, loud call-112 announcement; one tap for 112 or ambulance 108 | Android unit tests |
| 5 | "Jo best hai wo mujhe mail kar do" | Email written in their mail app with the place's Maps link, sent on one tap | `demo_hotel_email` 3/3 |
| 6 | "Vrindavan mein achhe hotels batao" → "compare karke batao" | Hotels with rating, how many reviews and price level, compared | `hotel_compare` 3/3 |

The ad: the Cardboard project "Retro Browser Launch" (see the memory note on Cardboard), 22 s, ending "Your personal
AI co-driver", "Coming soon", "few more hours", #tokenmaxxing.

## Built on 2026-11-10

- **Song and place memory** (`sam/taste.py`, `song_memory` tool): every song their music app plays is kept with when,
  where (~10 m), the town, the place Sam found or drove to there, and whether the car was stopped. Ask by place ("kal
  Lodhi Garden mein kaunsa gaana tha"), by song ("take me where we played Roobaroo"), and "chalao" plays it. Word
  matching, not Evon's arguments, decides what they meant; "forget everything" erases it too.
  `scripts/demo-song.sh` adds a play "yesterday" for a demo.
- **Instamart ordering** (`sam/instamart.py`, `order_groceries` + `place_grocery_order`): same Swiggy login as food
  (`scripts/swiggy_login.py`, 5-day token, refreshed by the server). Home address first, their go-to items' packs
  first, two other usuals offered. The order is placed only if their own words that turn are a yes, once per cart,
  never retried, cash on delivery only. Without a login, things go on the Blinkit/Zepto list as before.
- **Hotels compared**: Places results now carry review count and price level (same billing tier as rating).
- **Guards where Evon slipped in evals**: "mail" in their words is always an email; `suit_up` only when they say suit
  up; a place word they said picks the remembered song; places named in a message get their Maps links.
- **SOS** (Android): crash check 10 s (was 20); a second SMS with hospitals near the spot; "Call ambulance 108".

## How a crash is detected (`android/.../safety/CrashDetector.kt`)

Accelerometer over 4 g, while GPS showed over 20 km/h in the 8 s before, then stopped and still for 8 s. A pothole
keeps moving; a dropped phone had no speed. Android lets no app dial 112 or 108 itself, so those are one tap. Android's
Emergency Location Service sends the caller's location to 112 automatically only in Uttar Pradesh so far (Dec 2025).
Sam never texts 112 by itself: a false alarm would reach the police.

## Open

- Restart the server on the HPC for today's server changes to go live (`sam-server` tmux session).
- Nothing from today is committed yet (branch `feat/voice-core` also carries earlier uncommitted work).
- Stale evals, not today's: `calls_and_music` still expects "messages aren't possible", and Uber gets a search
  instead of "can't".
- Mem0 on the HPC logs "attempt to write a readonly database" during evals; memory writes fail there.
