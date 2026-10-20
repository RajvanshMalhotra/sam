# How Sam got better at understanding and answering

A log of the improvements to Sam's understanding and answering (commits `1f9b6fb` to `5399bae`, 2026-10-14 to
2026-10-17). Each entry gives the problem, its root cause, the fix and the measured result. The full tool audit
is in [tool-inventory.md](tool-inventory.md), and the feature list is in [features.md](features.md).

## How we worked

**Root cause first.** Each symptom was traced to what Evon saw or could not do before anything was changed. Rules
were added only where measurement showed nothing else worked. Phrase lists and keyword overrides were removed
wherever Evon could decide by itself.

**Measure on Hinglish Sam hasn't seen.** Every change was scored on held-out lines written the way Prisma transcribes
speech: Latin letters, lowercase, casual spellings and the odd misheard word.

| Eval | What it checks | Size |
|---|---|---|
| Real transcripts | Tool choice on real Prisma transcripts | 8 samples per line (3 was too noisy, ±7 points) |
| Hand-written routing lines | Tool choice | 96 lines |
| `intent_eval` | The tool, where to look and what to look for, in a journey state (driving, parked, arrived) | 89 requests: a dev split of 25 from the routing review and a test split of 64 new lines, judged only in aggregate |
| `answer_eval` | Whether the reply picks the right result for the moment (diet, favourites, time, music) | 7 moments, 6–8 samples each |
| Open-request hand set | Whether Sam asks back when it should | 40 open and 40 clear lines, written before any training data |
| Regression run | Nothing else broke | 443 server tests and the Android unit tests |

**The rules we kept to:**
- Change one variable at a time.
- Report results per stage and per category, not just overall.
- Never tune on test-split lines one by one.
- Replays use a fake-TTS test server, to spare the small Maps and Gnani quotas.

## The improvements

### 1. Evon picks the tool, with a hint (`1f9b6fb`)
- **Problem:** keyword overrides routed requests by phrase, and broke on anything worded differently.
- **Fix:** the overrides were removed. Evon picks the tool itself, and Laya, a small fine-tuned classifier, adds a
  hint.
- **Result:** keep the hint. Real transcripts are 90% with it and 83% without, and it takes 40–170 ms.

### 2. Memories out of the main call (`39df3cb`)
- **Problem:** memories in the main prompt pulled Evon toward the wrong tool.
- **Fix:** Evon chooses the tool without seeing memories. Memories come in only after the tool is chosen.
- **Result:** tool choice on the memory sets went from 97% to 99%, and irrelevant memories were ignored 98% of the
  time (95% before).

### 3. Read the request against the journey (`0d2e95d`)
- **Problem:** the tool audit showed the search scope was tied to the kind of place. Road needs could only be searched
  along the route and attractions only around the car, so "aage koi mandir aayega" had no tool that could answer it.
  A finished route also kept steering searches.
- **Fix:**
  - One search taking what and where.
  - A journey note each turn: driving, parked or arrived. A route counts as finished within 2 km of the
    destination and stopped.
  - Reminders for any place of a kind, not only places with the word in their name.
- **Result** (`intent_eval`, fully right):

  | Measure | Before | After |
  |---|---|---|
  | Test set | 67% | 84% |
  | Dev set | 57% | 82% |
  | Along the route | 53% | 85% |
  | Around here | 73% | 99% |
  | Monitoring ("batana jab…") | 36% | 79–83% |

### 4. One search that follows the journey (`974d47d`)
- **Problem:** three place tools overlapped, and Evon had to guess between them.
- **Fix:** one `search(what, near?, within_km?, exclude?)`. The journey decides where it looks:
  - **Driving:** along the route.
  - **Parked 10+ minutes or arrived:** around the car, with Swiggy too for food.
  - **`near` given:** around that town.

  The `destination` field was dropped because Evon filled it and started routes nobody asked for. Facts on the
  search's topic go in front of the results, instead of the old memory rewrite step.
- **Also added:**
  - Sam notices the time, the trip and the music playing.
  - A watch list re-searches every 20 km and never repeats a place.
  - A `phone` tool for alarms, timers, calendar entries and notes.
- **Result:**

  | Measure | Before | After |
  |---|---|---|
  | "Tell me when" requests | 83% | 97–100% |
  | Food along the route | 17% | 100% |
  | Searches in another town | 0–67% | 67–100% |
  | Real transcripts | 89% | 89% |

### 5. Asking back when a request is open (`5399bae`)
- **Problem:** "shaam ko kahin chalte hain" got a guess, not a question.
- **Root cause:** with thinking off, Evon cannot tell a vague request from a clear one. When asked a side "is this
  clear?" question, its "yes" probability was 0.98 on vague lines and 0.99 on clear ones. Even with thinking on, it
  agreed with hand labels on only 59–73 of 80 lines.

  | What we tried first | Vague requests asked about |
  |---|---|
  | A prompt rule "ask if unclear" | 11%, and it cut searches on clear requests |
  | A worked example | 11–17% |
  | An `ask_back` tool alone | 25% |
  | Evon's own yes/no | 0% or 100%, depending on the wording |

- **Fix:** two MuRIL classifiers, trained on about 7k lines. The roughly 450 open lines were hand-picked from Evon's
  candidates; the clear lines come from generated pools and Laya's labelled set.
  - They run beside the hint, about 15 ms each on CPU.
  - When both score at least 0.8, the turn is told to use `ask_back`, and Evon still writes the question itself.
- **Result:**
  - 33/40 open requests caught and 39/40 clear ones kept.
  - Asked by mistake: 0/30 real transcripts and about 1.5% of clear lines overall.
  - Live: "shaam ko kahin chalte hain" → "कुछ खाने का मन है या कहीं घूमने का?" in 0.43 s.
  - Still missed: "bore ho raha hoon", "kidhar chalein", "aaj kya scene hai".

### 6. The check before answering (`5399bae`)
- **Memory check:** memories on the search's topic are fetched while Maps searches. They go in the instruction to
  choose, ahead of the result list. Diet was respected 7/8 times and favourite chains 8/8.
- **Fact check:**
  - **The bug:** asked "petrol pump kahan hai", Evon sometimes recited a style sentence from its own prompt
    ("IndianOil pump 0.4 km आगे है") without searching.
  - **The cause:** the prompt's examples looked like real answers.
  - **The fix:** every example sentence now carries a marker. Any reply that contains the marker is dropped, and the
    turn is retried once with an instruction to look it up.
- **Tried and dropped:**

  | Approach | Result |
  |---|---|
  | A separate "pick the ids, then speak" step | 70%, +1 s, and it invented "Third Wave Coffee" |
  | A "read of the moment" made in parallel | 64–69%, 1.8–14 s |
  | Worked examples that choose with a reason | Invented facts ("Punjabi Tadka… pure veg") |
  | Thinking on the answer step | 71%, but +3.5 s |

  `answer_eval` stays at 62–71% whatever the variant, and the music's mood never changed a choice.

### 7. A conversation eval, and Evon thinks (`3da385d`)
- **Problem:** one test session on the page (cafes in Delhi, Big Chill, a hotel in Vrindavan) broke in six ways that
  none of our single-line sets caught. They check one request at a time, so follow-ups, corrections, mishearings,
  counts and things Sam can't do were never tested together.
- **How it is measured now:** `server/evals/convo.py` runs whole conversations through Sam's real session code: the
  prompt, hint, ask-back, tools, retries, memory and speech queue. They run against a stand-in Maps and web
  (`evals/world.py`), so no quota is spent.
  - **Scenarios** (`evals/scenarios.py`): 21 conversations and 66 turns, written the way people talk to Sam (rambling
    Hinglish, plain English, misheard words). They cover follow-ups ("three more", "doosra wala", "wahin chalo"),
    corrections, counts ("top 3", "sirf ek"), prices and booking, things Sam can't do, SOS, phone jobs, memory, late
    night and driving.
  - **Checks on every reply:** that it answers, invents no place, price or distance, doesn't narrate ("let me
    check"), uses the user's language and stays short.
  - **Each turn also says what a good reply must do,** loosely enough that a question back passes where it fits.
- **Root causes it found and fixed:**

  | Failure | Cause | Fix |
  |---|---|---|
  | "three more" returned the same five, then nothing | `exclude` was matched against names; Evon passes place_ids | Exclude by place_id too |
  | "mujhe star bucks jaana hai" → "Starbucks नहीं मिला" | A route to the words they said ("star bucks") failed and took the search down with it | A failed route never sinks the search |
  | Silence after three searches | The last round removed the tools without saying why; Evon answered nothing | The last round says "answer now from what you found" |
  | English questions answered in Hindi | "Reply in English" was buried in a Hinglish prompt | The turn's note says they spoke English |
  | "Top five cafes" → two | The results' instruction said "one or two" | As many as they asked for, else one or two |
  | "Price compare karo" → "I can't" | Web search didn't mention prices | Web search covers prices, rates and where to book |
  | "Route to India Gate" in Hindi for an English speaker | Fixed confirmations were Hindi only | An English version of each |

- **Thinking, measured on the same 66 turns (3 runs each):**

  | | Turns right | First sentence (one user) |
  |---|---|---|
  | Before the fixes, thinking off | 70% | 0.9 s |
  | Fixes, thinking off | 75% | 0.9 s |
  | Fixes, thinking on (256 tokens) | **81–84%** | **2.2 s** (90th 3.0 s) |

  Before the fixes, thinking gained only 2 points: the broken tools around it hid what it could do. After them,
  thinking fixed the things Sam can't do (12/12 vs 3/12), hotel prices (3/3 vs 0/3), Big Chill and "top 3".
  It is now on for the turn only. vLLM 0.31's `thinking_token_budget` caps it at 256 tokens, and the speller,
  search-topic and barge-in calls stay fast. The turn timeout is 25 s with thinking. Two traps found on the way:
  - **The last, tool-less round** thought "let's search again", couldn't, and said nothing. It no longer thinks;
    its only job is to say what was found.
  - **Thinking cut off at the cap** went on in the reply ("Hmm, maybe another search…"), which would be spoken. A
    round that reaches the cap is asked again without thinking. Empty replies went from 6 to 1 in 198.

### 8. Lookups started while Evon thinks (built, off)
- **Idea:** while the thinking call decides (1–2 s), a quick call with thinking off guesses the lookups, and those
  start at once. A lookup Evon then asks for too is already done. Only lookups that change nothing run early: a
  search (unless it starts a route), the web, trip status, memory. `EarlyLookups` in `server/sam/turn.py`.
- **Measured** on the conversation eval:

  | | Turns right | Guesses Evon also asked for | First sentence, median |
  |---|---|---|---|
  | Without | 81% | – | 4.1 s (6 at once) / 1.2 s (one user) |
  | With | 79% | 31 of 90 | 4.3 s (6 at once) / 1.6 s (one user) |

- **Why it doesn't pay:** the two calls agree on what to look for but not the details. The radius differs (100 vs
  150 km), or the thinking call adds the car's own town as `near`. Each miss is an extra Maps call against a small
  quota. It stays behind `SAM_EARLY_LOOKUPS`, off.
- **Found on the way:** on the highway, the thinking call sometimes searches "agla petrol pump" around the
  destination (`near: "chandigarh", within_km: 300`) instead of along the road.

### 9. Calls and Spotify; the last hidden caps (2026-10-17)
- **Calls:** `call(who)` sends the name to the phone. The app looks it up in the phone's contacts, which never leave
  the phone, and dials through Android's telecom service, on speaker unless a car kit is connected (as SOS calls
  do).
  - Family words match how people save them ("Mummy" → "Mom" or "Maa").
  - Two matches come back to Sam as a question: "2 नाम मिले: Rahul Gupta, Rahul Sharma। किसे call करूँ?"
  - No match: "Contacts में X नहीं मिला".
- **Music:** `music(play | pause | resume | next | previous, what)`. "Play" asks Spotify to play from search (the
  request voice assistants use), or any music app if Spotify isn't installed. Pause and skip are media keys, sent to
  whichever app is playing.
- **Messages, bookings and payments** are still things Sam says it can't do.
- **Why three tools and not one:** a single `phone` tool with ten actions became a catch-all. "Nidhivan wala book kar
  do" played the hotel's name on Spotify (3 of 3), and "message bhej do" saved a note it said was sent. As `call`,
  `music` and `phone` (alarm, timer, calendar, note), each says plainly what it can't do: calls and music now pass
  31 of 32.
- **"Top five" got two:** `MAX_SENTENCES = 2` in the turn code dropped everything after the second sentence,
  whatever Evon wrote. It is 5 now, and brevity is left to the persona. Top five: 4/4.
- **The highway search went to the destination:** for "agla petrol pump" while driving to Chandigarh, thinking wrote
  `near: Chandigarh, within_km: 300`. A field called `near` read as "say where". It is `in_town` now, "only when
  they want something in another town", and the journey note says a search without it looks along the road. Dhaba
  0/3 → 4/4, and "Chandigarh pahunch ke hotel" stays 4/4.
- **Each search result says where it looked** ("along the road ahead to Chandigarh", "around the car", "around
  Vrindavan").
- **Conversation eval, 70 turns, 4 runs, thinking 256:** **89%** of turns right; first sentence 4.0 s with 6 at once.

### 10. Hotels and trips: everything up to paying (2026-10-17)
- **What you asked for:** a flat "I can't book" was wrong. Sam should be the friend who knows the place: work out what's
  needed, look it up, and get you to the point of paying.
- **Persona:**
  - Think about what fits: near the temples in Vrindavan, the lakes and old city in Udaipur, ratings, food.
  - Show the best one or two first.
  - Ask only when it can't go on without the answer (dates and people before a booking), and use what you already
    said.
  - For a trip, say a short plan and save the full one as a phone note.
  - Never say "booked" or "confirmed".
- **`open_booking(hotel, town, check_in, check_out, adults, rooms)`:** Booking.com's page for that hotel, filled in,
  arrives on the phone as a notification to tap. It is never opened over the road while you drive. You pick the
  room and pay there. Dates in the past, check-out before check-in, or dates given as "kal" are sent back to Evon,
  which then asks.
- **`in_town` also takes a landmark:** "Banke Bihari ke paas hotel".
- **Food results now say** that Maps knows names, not menus. Sam had told a vegetarian that Punjabi Tadka Dhaba was
  "pure vegetarian".
- **Thinking cut off at the cap** is now detected by characters as well as chunks: under load, a chunk carries
  several tokens, and reasoning leaked into speech.
- **Measured** (77 turns, 4 runs):

  | | Result |
  |---|---|
  | Udaipur plan, 4-star hotel for four, booking | 11/12 |
  | Hotel near Banke Bihari | 3/4 |
  | Vrindavan booking step by step | 6/12 |
  | All 77 turns | 84% |

  In the Vrindavan booking, it sometimes sends the page before asking the checkout date.
- **On noise:** the previous version, rerun the same day, scored 86% on the old turns, not the 90% measured once
  before. Runs differ by about ±4 points, so compare versions in back-to-back runs, never against an old number.

### 11. After Sam speaks: a judge for follow-ups, and a mute button (2026-10-18)
- **The problem:** for 5 s after Sam speaks, anything said becomes a request without "Hey Sam". "theek hai", "ok
  thanks", a passenger's call or someone singing got an answer.
- **The judge:** the app now marks these as follow-ups. Evon, without thinking and at temperature 0, gets one short
  question that includes Sam's last line: a request, a closing, or not for Sam. It runs beside the Laya hint and
  the ask-back classifier, so a follow-up waits no longer. A closing or talk to someone else gets no reply. When
  unsure or slow, Sam answers.
- **Measured** (`evals/followup.py`; 47 written moments and 24 held-out ones):

  | | Written | Held-out |
  |---|---|---|
  | Real requests dropped | 1/40 | 0/20 |
  | Closings caught | 20/30 | 6/16 |
  | Talk to others caught | 5/24 | 2/12 |

  From the words alone, "beta seat belt lagao" reads as said to Sam: thinking didn't fix it either. The **mute
  button** covers that.
- **Two traps on the way:**
  - Labels "answer / done / ignore" came back as "Answer: done", and the first word won, so everything was
    answered.
  - At temperature 0.6, 8 real requests in 60 were dropped.
- **Mute:** a button in the app (next to Start/Stop), Mute/Unmute on Sam's notification (usable from the lock
  screen), and one on the test page. Muted, the mic is off for Sam: no wake word, no follow-up, nothing overheard; a
  request half-said is closed. Sam can still speak (reminders, SOS).
- **The APK install failure:** the new builds were debug-signed, and the installed app is signed with Sam's own
  key, so Android refused the update. Tester APKs are now `assembleRelease`, checked to carry the same certificate.

### 12. The wake word: what was really wrong (2026-10-18)
- **"Teach Sam your voice" recorded the wrong audio.** All 10 of the user's "Hey Sam" clips, transcribed by Prisma,
  were bits of a conversation ("toh sam is like you know", "matlab beech mein", two silent), and so were the near
  misses. The personal check, trained on them, added about 12 false wakes an hour. It could never block a wake: it
  takes the higher of its score and the shared model's. It has been set aside. Enrolling now sends each clip to
  Prisma (`/wake/check`), and only one that says "Hey Sam" counts; otherwise Sam says what it heard and asks again.
- **The shared model on Indian voices is fine when the audio is clean.** 192 clips from 16 Gnani Timbre voices,
  which neither model trained on (`infra/hpc/wake/gen_indian_test.py`, `compare.py`), at threshold 0.5:

  | | Old (openWakeWord, Piper voices) | LiveKit, India voices (6k samples, 50k steps) |
  |---|---|---|
  | "Hey Sam", clean | 94% | 80% |
  | In road noise, 10 dB | 74% | 42% |
  | In road noise, 5 dB | 65% | 29% |
  | Near misses woke | 21% | 1–3% |
  | False wakes per hour (10.7 h) | 0.00 | 0.75 |

  The quick LiveKit run rejects near misses far better but misses more "Hey Sam"s. A full-scale run (25k samples,
  100k steps, as LiveKit trains) is next.
- **LiveKit's wake word, four ways** (192 Indian-voice clips; 10.7 h of general audio; threshold 0.5):

  | Model | Clean | Road 10 dB | Road 5 dB | Near misses | False wakes/h |
  |---|---|---|---|---|---|
  | **Current (openWakeWord, our car-noise training)** | 94% | **74%** | **65%** | 21% / 15% | **0.00** |
  | LiveKit docs recipe as is (Piper English, 25k, 100k steps) | 81% | 26% | 19% | 9% / 5% | 0.75 |
  | LiveKit, India voices (VoxCPM, 6k) | 80% | 42% | 29% | 1% / 3% | 0.75 |
  | LiveKit, India voices, cleaned by Whisper | **95%** | 46% | 30% | **4% / 3%** | 0.19 |
  | Current AND cleaned (0.5 / 0.05, within 0.5 s) | 94% | 66% | 49% | 12% / 8% | 0.00 |

  - The docs recipe matches LiveKit's numbers on its own validation (93% recall, 0.15 false wakes/h), but those clips
    are its own TTS voices: it doesn't carry over to Indian voices or road noise.
  - VoxCPM voice design often didn't say "Hey Sam": Whisper kept 66% of the positives. It also found 4% of near
    misses that sounded like it. Filtering them took clean recall from 57% to 95%.
  - Every LiveKit model is weak in road noise. Retraining the cleaned one with car noise as ours was trained (road
    noise in 2/3 of mixes, SNR down to 0 dB) changed nothing: 45% at 10 dB, 0.65 false wakes/h. Noise strength isn't
    the cause. The current model stays. Next evidence: the user's real recordings from the fixed enrollment.
- **Still unknown:** why the user's live attempts score 0.01–0.45. The likeliest cause is the audio path (the test
  page's echo cancellation and gain control), not the accent. Clean recordings from the fixed enrollment will show
  it.

## Where the time goes

A search turn, live replay on a quiet GPU, timed from when they stop talking:

| Step | Done at |
|---|---|
| Laya hint and the ask-back classifiers (in parallel) | 40–170 ms |
| Evon's tool call | 330–800 ms |
| Maps search done (memories fetched alongside) | 520–1,150 ms |
| First sentence written | 1,040–1,670 ms |
| Speech starts | about +350 ms |

- The speller can add up to 300 ms to the first sentence.
- The only free parallel window is about 0.7–1.2 s, before the search results arrive. It already holds the hint, the
  classifiers and the memory fetch.
- Unlimited thinking took 3–14 s on the shared GPU. With a 256-token cap it adds about 1.3 s for one user, and it is
  on for turns since `3da385d`.

## Listening and turn-taking

- **Speech detection:** Silero VAD v5, run directly on the phone and the test page (the same model pipecat wraps). A
  turn ends after 1 s of silence.
- **End of turn:** our own MuRIL model plus a word rule decide whether a request is finished. On 80 test requests, it
  answered 40/40 finished requests and held 36/40 mid-thought ones:

  | Method | Finished, answered | Mid-thought, held |
  |---|---|---|
  | MuRIL model + word rule (shipped) | 40/40 | 36/40 |
  | LiveKit's turn detector | 31/40 | 23/40 |

- Pipecat's audio-based Smart Turn has not been measured.

## Still open
- Plain boredom phrases need more open-ended training lines.
- The music's mood doesn't change which place Sam picks.
- The first-sentence speller costs up to 300 ms.
- Turns still failing in the conversation eval: asking back with family ("bachhon ke saath kahin chalein"), a
  place they have already been to suggested again, "coal" acted on, and "book kar do" adding a stop.
- Thinking time could be hidden by running a fast call's searches while the thinking call decides.
- Not yet measured: pipecat's Smart Turn.
- Not yet tested live: asking back on the phone and on the test page.

## Where things live
- **Server:** `server/sam/openreq.py` (ask-back classifiers), `server/sam/turn.py` (example-marker check), and
  `server/sam/session.py` (parallel hint and classifiers, timing marks).
- **Models on the HPC:** `~/research_1/models/` (`open_onnx`, `open_onnx3`, `eou_onnx`), set in `infra/hpc/env.sh`.
- **Conversation eval:** `server/evals/` (`convo.py`, `scenarios.py`, `world.py`). Run from `server/` on the HPC:
  `uv run python evals/convo.py <label> 3`, with `THINK=256` for thinking; `--rescore <file.jsonl>` scores a saved
  run again.
- **Eval scripts:** `intent_eval.py`, `answer_eval.py`, `ask_eval.py`, `tool_eval.py` and the `open_*.py` training
  scripts, in `~/research_1/evals` on the HPC.

## 13. No open mic after Sam speaks; wake threshold 0.4 (2026-10-19)

- **Sam stops listening when he stops talking.** The 5-second window after each answer (8 s after "bas") in which
  speech started a turn without "Hey Sam" is gone, on the phone (`ListenController`) and the test page. It made Sam
  answer "theek hai" and talk not meant for him; the follow-up judge only caught 6 of 16 closings. Every turn now
  starts with "Hey Sam" (or, on the test page, talking over Sam while he speaks). The server's judge stays for
  older installed APKs that still send `follow_up`.
- **Wake threshold 0.5 → 0.4** on both, the personal check mapped onto the same value. Trades a few more near-miss
  wakes for more "Hey Sam"s caught in road noise.

## 14. Trip plans to your own WhatsApp (2026-10-20)

- **send_whatsapp** sends a plan or shortlist to the driver's own number through Meta's WhatsApp Cloud API
  (`server/sam/whatsapp.py`). Google Maps links come from the place ids Sam found, never from Evon's own words.
- **Only to the driver.** "Rahul ko bhi whatsapp kar do" went to the driver as "bhej diya" in 4 of 4 runs. The tool
  now asks who it's for, and the driver's own words ("X ko … bhej") override Evon's "me". Sam says he can't message
  Rahul and offers to send it to the driver to forward: 4/4 after the fix.
- **On the conversation eval:** sent to the driver when asked, 3/4 (in the other run it searched again first).
- **Limits of the test number:** WhatsApp delivers free text only within 24 h of the driver's last message to Sam's
  number, so send it a "hi" before a drive. A send outside that window is accepted by the API and fails later,
  so Sam can't tell. The API Setup page's temporary token lasts 24 h.

## 15. WhatsApp through the phone, not Meta's API (2026-10-20)

- **Meta blocks the Cloud API for an unverified business.** Even the test number fails with 131031 "Business Account
  locked"; WhatsApp Manager says "Account restricted … you will need to verify your business". A card and a
  complete business profile were not enough.
- **So the phone's own WhatsApp does it.** send_whatsapp makes the message (with Google Maps links from Sam's place ids),
  and the phone posts a notification that opens WhatsApp with it written, in the right chat: tap Send. The contact
  is found on the phone. It needs no business account, and works for other people too.
- **Sam says it's ready, never that it was sent.** On the conversation eval: "Rahul ko bhi whatsapp kar do" 4/4,
  "mujhe whatsapp pe bhej do" 3/4.
- The Cloud API stays for later (`SAM_WHATSAPP_VIA_API=true` once Meta verifies the business): hands-free to the
  driver's own number.
