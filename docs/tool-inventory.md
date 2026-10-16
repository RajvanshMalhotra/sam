# Sam's tools: what each can actually do

Audit for intent routing (2026-10-16), against `server/sam/tools.py` at `39df3cb`. This covers what the code does,
not what the descriptions say.

## Place and route tools

| Tool | Serves | Spatial scope | What it can find | Limits |
|---|---|---|---|---|
| `find_places_ahead` | A practical stop | Along the route ahead (50 km corridor) if one is active; otherwise around the car | Any Maps text search: `query` overrides the category, so "mandir" or "Starbucks" works | The description and the `category` enum say road needs only (fuel, food, coffee, washroom, ATM, hospital, mechanic, hotel). A route left over after arriving is still used. You can't ask for "around me" while a route is active |
| `find_food` | What to eat or drink now | Around the car (Swiggy, Maps fallback) | Dishes, cuisines, chains, with open-now and matching dishes | Not route-aware. Overlaps with `find_places_ahead(food)` |
| `find_places_to_visit` | Discovery: somewhere to go and see | Around the car (default 60 km) or around a named town (`near`) | Attractions only (Maps types: temples, lakes, parks, forts, museums...) | Never along the route, so "aage koi mandir aayega" has no tool that answers it |
| `start_navigation` | Journey control | – | Starts a route to a place or a found `place_id`; can plan stops (`stop_for`) | Can't end a trip. Arrival doesn't clear the route |
| `add_stop` | Journey control | The active route | Adds a found place as a waypoint | Only places found by `find_places_ahead` |
| `remind_before_stop` | Monitoring | The rest of the active route | Finds up to 5 matching places on the route *now* and speaks N minutes before each (`every`) | It's a snapshot, not a watch: nothing is searched again later. A kind of place fails unless the place's *name* contains the word ("mandir" never matches "Shri Krishna Temple"; "washroom" rarely matches) |

## Other tools

| Tool | Serves | Limits |
|---|---|---|
| `what_i_remember` | Memory retrieval: lists every fact | Returns everything, not the one fact asked about |
| `forget_memory` | Erasing memories | – |
| `trip_status` | Distance and ETA | Needs a route |
| `web_search` | Facts, news, recommendations elsewhere | No distances |
| `set_mode`, `quote_line` | Persona | – |

## Journey context Evon sees today

Each turn, Evon sees one line: "Going to X, N km and M minutes left. Stops: ..." (or "No active route"), plus the
nearest town. It does not see:
- whether the car is moving or parked;
- reminders that are set;
- what the user said they want on this trip;
- whether the route has gone stale.

## What the audit shows

1. **Two dimensions are tied together.** The spatial scope (along the route, around here, in another town) is fixed
   by the kind of place: road needs can be searched along the route, attractions only around here. So a temple
   ahead, or a washroom around the hotel during a trip, has no right tool.
2. **Monitoring a kind of place doesn't work.** "Mandir aaye toh batana" and "washroom aaye toh batana" fail. Even
   when it works, it watches only the places found at that moment.
3. **The descriptions route by phrase** ("'rukne ki jagah' for the night", "mandir, gurudwara",
   "'ghoomne ki jagah'"), not by capability.
4. **The journey isn't a state.** A route lives on after arrival, and the parked-versus-driving state is never
   shown.

## What changed (2026-10-16)

| Finding | Change | Measured (intent_eval, 6 samples per line) |
|---|---|---|
| Spatial scope fixed by the kind of place | `find_places_ahead` became `find_places(what, where: route / here / town, near)`; any kind of place can be searched anywhere | Along the route 53% → 85%; around here 73% → 99% |
| A finished route still steered searches | Navigator knows `arrived` (within 2 km, stopped). The journey note says driving, parked or arrived, and a finished route isn't "ahead" | Searches after arriving go around here |
| Monitoring a kind didn't work | `remind_before_stop(any_of_kind)` skips the name check. One worked example of keeping watch, plus one prompt line on now-or-later | Monitoring 36% → 79–83% |
| Descriptions routed by phrase | Descriptions say what each tool can do; the phrase lists are gone | Part of the total |
| Tailoring could change the request ("temple near forts") | A `find_places` search is never rewritten by a taste: only diet or stay needs, or a favourite that is or sells the thing, can narrow it | Covered by tests |

Overall, on 89 requests (25 from the routing doc, 64 new): fully right 66% → 84%. Real transcripts stayed at 90%,
and hand-written lines went 84% → 85%.

**Experiments that didn't help**
- Folding "tell me later" into the search tool as a field: monitoring fell to 0%, required or not. Evon leaves the
  field out.
- Renaming the reminder tool: 50% → 58%.
- Removing the worked examples: 67% → 65%.

**Still failing**
- A hotel in the destination town while driving there: 0/6. Evon searches along the route.
- Requests that point to a memory: about 72%.
- "shaam ko kahin chalte hain" (open-ended, needs a preference): often answered without a tool.
- Food along the route usually goes to the Swiggy search around the car.

## One search, observations, phone apps (2026-10-16, later)

Following the review's direction: let Evon decide, with fewer lines to guess at.

- **`search(what, near?, within_km?, exclude?)`** replaces `find_places`, `find_food` and `find_places_to_visit`. Where
  it looks follows the journey:
  - while driving a route: along the route ahead;
  - parked for 10 minutes or more, or arrived: around the car, with Swiggy too for food;
  - when Evon gives `near`: around that town.

  There is no `destination` field any more: Evon filled it for "Chandigarh mein hotel" and started a route there.
- **No more rewriting searches with memories.** The facts on the search's topic go into the results, in the
  instruction to choose, ahead of the list.
- **What Sam notices** each turn: the time, the trip (driving, parked for N minutes, or arrived) and the songs playing.
  Android reads the songs from media sessions; this needs notification access.
- **A watch list:** a kind or chain to be told about is looked for again every 20 km and never announced twice.
- **`phone(action: alarm | timer | calendar | note)`:** done by the phone's own apps.

**Measured** (intent_eval 6 samples per line; real transcripts 8 per line):

| | Before (0d2e95d) | After |
|---|---|---|
| Test set, fully right | 85% | 86–91% (repeat runs vary by about ±5 points) |
| Real transcripts | 89% | 89% |
| Hand-written lines | 86% | 85% |
| "Tell me when" requests | 83% | 97–100% |
| Food along the route | 17% | 100% |
| Searches in another town | 0–67% | 67–100% |

**Picking among results** (answer_eval, 7 situations x6): 64%.
- Diet, favourites and a favourite that isn't among the results are mostly handled.
- The mood from the music is never used ("temple, evening with Punjabi songs" 0/6).
- Thinking on the answer step reaches 71% but adds about 3.5 s per reply, so it is off.

**Tried and dropped**
- A prompt line asking Evon to ask when a request is unclear: no better questions, and fewer searches on clear
  requests.
- Thinking on the answer step: see above.

## Asking back, the pre-answer check, and where the time goes (2026-10-16, night)

**Where a search turn's time goes** (live replay, quiet GPU, ms after they stop talking):

| Step | Done at |
|---|---|
| Laya hint | 40–170 |
| Evon's tool call | 330–800 |
| Maps search done | 520–1,150 |
| First words of the answer | +100 |
| First sentence | 1,040–1,670 |
| Real speech | +~350 |

- **The hint stays.** Without it, real transcripts fall from 90% to 83%.
- **Memories are now read while Maps searches**, not after.
- **A thinking pass doesn't fit anywhere.** It takes 3–14 s on the shared GPU. The only free window is about 0.7–1.2 s,
  between the end of speech and the search results.

**The check just before answering.** Each was measured on `answer_eval`: 7 moments, 6–8 samples each.

| Approach | Result |
|---|---|
| Memories in the "choose" line, before the list (shipped) | Diet 7/8, favourites 8/8; overall 64–71% |
| A separate "pick the ids, then speak" step | 70%. Fixed diet (8/8) but invented "Third Wave Coffee" for CCD; +1 s |
| A "read of the moment" made in parallel | 69% (fast, 1.8 s) / 64% (thinking, 14 s) |
| Worked examples that choose with a reason | Shorter, reasoned replies, but invented facts ("Punjabi Tadka… pure veg") |

The music's mood never changed a choice in any variant.

**A real fact problem found and fixed.** Asked "petrol pump kahan hai", Evon sometimes spoke the system prompt's own
style sentence ("IndianOil pump 0.4 km आगे है") with no search. Those sentences now carry the example marker, so they
are never said, and the turn is retried once with the instruction to look it up.

**Asking back.**

| Approach | Vague requests asked about |
|---|---|
| A prompt line | 11% (it also cut searches on clear requests) |
| A worked example | 11% |
| An `ask_back` tool | 25% |
| Tool and example together | 17% |
| A side yes/no question to Evon | 0% or 100%, depending on the wording |

Evon's "yes" probability was 0.98–0.99 for both vague and clear lines. Even Evon with thinking agreed with hand labels
only 59–73/80, so it couldn't label training data either.

The fix is two MuRIL classifiers:
- Trained on about 7k lines. The open ones were hand-picked from Evon's candidates (about 450), and the said ones come
  from generated pools plus Laya's labelled set.
- Both must score at least 0.8; then the turn is told to use `ask_back`.
- Hand test set: 33/40 open caught, 39/40 said kept.
- Asked by mistake: 0/30 real transcripts, 1/96 hand routing lines ("chai kahan milegi"), 2 of the intent set ("kahin
  sunset dekhne chalein", "lunch kahan karein yahan").
- Still missed: plain boredom ("bore ho raha hoon"), "kidhar chalein", "aaj kya scene hai".
