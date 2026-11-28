"""Whole conversations through Sam's real session code (prompt, hint, ask-back, tools, retries, memory, speech
queue) against the stand-in world in world.py. Every reply is checked against its turn's expectations and against
rules any reply must keep: answer, invent nothing, no "let me check", the user's language, short enough.

    cd server && uv run python evals/convo.py <label> [runs per conversation] [conversation ids...]
Env: THINK=<tokens> turns thinking on, capped at that many thinking tokens; EARLY=1 starts guessed lookups early; MEM=0 runs without memory; OUT=<file.jsonl>.
     REAL_MAPS=1 uses Google's real Routes and Places (each search is a paid call: run few); WA=1 records WhatsApp
     messages as the Twilio path sends them, instead of the phone's tap-to-send.
Needs the HPC services: vLLM (Evon), Laya hint, embeddings (for memory)."""
import asyncio
import difflib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sam.adapters.fake import FakeStt, FakeTts            # noqa: E402
from sam.adapters.openai_compat import OpenAICompatLlm    # noqa: E402
from sam.app import memory_from                           # noqa: E402
from sam.config import Settings                           # noqa: E402
from sam.hint import ToolHint                             # noqa: E402
from sam.memory import NoMemory                           # noqa: E402
from sam.navigator import Navigator                       # noqa: E402
from sam.openreq import OpenRequest                       # noqa: E402
from sam.session import Session                           # noqa: E402
from sam.shopping import ShoppingLists                    # noqa: E402
from sam.taste import Taste                                # noqa: E402
from sam.instamart import Instamart                        # noqa: E402
from sam.store import MemoryTripStore                     # noqa: E402
from sam.turn import DIDNT_HEAR, FILLERS, TOO_SLOW        # noqa: E402
from scenarios import CONVERSATIONS, C, T                 # noqa: E402
from world import PLACES, WorldInstamart, WorldPlaces, WorldRoutes, WorldWeb, town_point   # noqa: E402

THINK = int(os.environ.get("THINK", 0))            # thinking on, with at most this many thinking tokens
# well-known names that are not in the world: saying one means it was made up
NOT_IN_WORLD = r"(?i)third wave|chaayos|barista|costa|mcdonald|kfc|burger king|subway|pizza hut|cafe delhi heights|" \
               r"social\b|hard rock|oberoi|leela|itc maurya|radisson|oyo|blue tokai .*(cp|connaught)|sagar ratna|" \
               r"bukhara|indian accent|wenger|keventers|nathu|bikaner house|mannat haveli|pind balluchi"
ASKS = r"(?i)बता(ओ|इए|इये|एं|ना)|कितने|कब |कौन सा|which one|how many|what dates|when (are|will)"   # "?" or not
NARRATION = r"(?i)\blet me\b|\bi'?ll (check|search|look|find)|\bsearching\b|search (again|karti)|एक मिनट|ek minute"
HINDI_WORDS = {"hai", "hain", "kya", "mujhe", "batao", "chalo", "kahan", "yaar", "nahi", "karo", "hoon", "kuch",
               "aur", "toh", "mein", "wala", "wale", "accha", "achha", "theek", "kitna", "kitni", "jaana", "khana",
               "lagao", "bhi", "abhi", "koi", "ke", "ki", "ka", "raha", "rahi", "ek", "sunao", "bolo", "mera", "meri",
               "tum", "tumhe", "aap", "wahan", "yahan", "gaya", "tha", "thi", "chahiye", "bata", "dena", "kar", "ko",
               "se", "lo", "baje", "kal", "aaj", "subah", "raat", "chalein", "sab", "bahut", "ji", "haan"}
WORLD_NAMES = sorted({p.name for p in PLACES}, key=len, reverse=True)
LANDMARKS = {p.name for p in PLACES if re.search(r"tourist|sights|lake|palace|monument", p.kinds)}


def short(name: str) -> str:
    return name.split(" - ")[0].casefold()


DEVA = dict(list(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह",     # a nukta (़) is a separate mark, dropped below
                ["k", "kh", "g", "gh", "n", "ch", "chh", "j", "jh", "n", "t", "th", "d", "dh", "n", "t", "th", "d", "dh",
                 "n", "p", "ph", "b", "bh", "m", "y", "r", "l", "v", "sh", "sh", "s", "h"])) + [("ं", "n"), ("ँ", "n")])


def skeleton(text: str) -> str:
    """Consonants only, so 'स्थानेश्वर' and 'Sthaneshwar' meet: 'sthnshvr'."""
    out = "".join(DEVA.get(ch, ch) for ch in text.casefold())
    out = out.replace("w", "v").replace("ph", "f").replace("z", "j").replace("q", "k").replace("c", "k")
    out = out.replace("kh", "k").replace("gh", "g").replace("th", "t").replace("dh", "d").replace("bh", "b")
    out = out.replace("sh", "s").replace("chh", "k").replace("ch", "k").replace("kk", "k")
    out = re.sub(r"[^bdfgjklmnprstvy ]", "", out).replace("vy", "v")
    return re.sub(r"(.)\1+", r"\1", out)


GENERIC = {"hotel", "cafe", "the", "sri", "shree", "shri", "hp", "indian", "sector", "big", "new", "hotels", "restaurant"}


def _close(a: str, b: str) -> bool:
    return a == b or (len(a) >= 5 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.85)


def named(reply: str, names, loose: bool = True) -> list[str]:
    """Which of these place names the reply says (longest first, so 'Domino's Pizza' isn't also 'Domino's').
    A name written in Devanagari counts when its first telling word, or its first two words, sound the same."""
    text, out = reply.casefold(), []
    words = [skeleton(w).replace(" ", "") for w in re.findall(r"[\u0900-\u097F]+", reply)]
    deva = set(words) | {a + b for a, b in zip(words, words[1:])}
    for n in sorted(set(names), key=len, reverse=True):
        key = short(n)
        if key in text:
            out.append(n)
            text = text.replace(key, " ")
            continue
        parts = re.findall(r"[a-z']+", key)
        telling = next((w for w in parts if w not in GENERIC), "")
        if loose and len(parts) > 2 and re.search(rf"\b{re.escape(' '.join(parts[:2]))}\b", text) or (
                loose and len(telling) >= 6 and telling not in ("petrol", "temple", "mandir", "garden") and
                re.search(rf"\b{re.escape(telling)}\b", text)):
            out.append(n)
            continue
        first = skeleton(telling).replace(" ", "")
        two = skeleton(" ".join(parts[:2])).replace(" ", "")
        if loose and deva and ((len(first) >= 4 and any(_close(first, w) for w in deva))
                     or (len(parts) > 1 and len(two) >= 5 and any(_close(two, w) for w in deva))):
            out.append(n)
    return out


def numbers(blob: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\.?\d*", blob)]


def language(text: str) -> str | None:
    words = set(re.findall(r"[a-z']+", text.casefold()))
    hits = len(words & HINDI_WORDS)
    return "hi" if hits >= 2 else "en" if hits == 0 and len(words) >= 4 else None


def devanagari_share(text: str) -> float:
    letters = [ch for ch in text if ch.isalpha()]
    return sum("ऀ" <= ch <= "ॿ" for ch in letters) / max(1, len(letters))


class Sim:
    """The clock the session, navigator and journey note read: real seconds plus minutes we skip between turns."""
    def __init__(self, when):
        self.start_real, self.offset, self.when = time.time(), 0.0, when

    def clock(self) -> float:
        return time.time() + self.offset

    def now(self):
        from datetime import timedelta
        return self.when + timedelta(seconds=self.clock() - self.start_real)


async def run_conversation(conv: C, http: httpx.AsyncClient, settings: Settings, open_req: OpenRequest, llm,
                           run_no: int = 0, turn_llm=None):
    sim = Sim(conv.when)
    frames: list[dict] = []

    async def send_text(raw: str):
        frames.append(json.loads(raw))

    async def send_bytes(_: bytes):
        pass

    memdir = None
    if os.environ.get("MEM", "1") != "0":
        memdir = tempfile.mkdtemp(prefix="sam-eval-mem-")
        memory = memory_from(settings.model_copy(update={"memory_enabled": True, "memory_path": memdir}))
    else:
        memory = NoMemory()
    places, routes, web = WorldPlaces(now=sim.now), WorldRoutes(), WorldWeb()   # opening hours follow its clock
    if os.environ.get("REAL_MAPS") == "1":
        from sam.google_places import PlacesClient
        from sam.google_routes import RoutesClient
        places, routes = PlacesClient(http, settings.google_maps_api_key), RoutesClient(http, settings.google_maps_api_key)
    taste = Taste(Path(tempfile.mkdtemp(prefix="sam-taste-")))
    for title, artist, when, place, town, at in conv.songs:     # earlier drives' songs, with where they played
        taste.record(f"eval-{conv.id}", title, artist, "earlier", when, at=at, town=town, place=place)
    whatsapp = None
    if os.environ.get("WA") == "1":
        class RecordedWhatsApp:   # the server's own send, as through Twilio, but kept here
            async def send(self, text):
                print(f"  [whatsapp to me]\n{text}\n", flush=True)
        whatsapp = RecordedWhatsApp()
    session = Session(send_text, send_bytes, stt=FakeStt(), llm=llm, tts=FakeTts(), store=MemoryTripStore(),
                      navigator=Navigator(routes, places, settings.corridor_km, clock=sim.clock), clock=sim.clock,
                      now=sim.now, search=web, memory=memory, food=None, turn_timeout=90 if THINK else 15,
                      hint=ToolHint(http, settings.laya_url) if settings.laya_url else None, open_request=open_req,
                      turn_llm=turn_llm, early_lookups=os.environ.get("EARLY") == "1",
                      shopping=ShoppingLists(Path(tempfile.mkdtemp(prefix="sam-shopping-"))), whatsapp=whatsapp,
                      taste=taste)
    if conv.instamart:
        session._tools._groceries = Instamart(WorldInstamart())
    turn_calls: list[tuple[str, dict, dict]] = []
    real_run = session._tools.run

    async def recording_run(call):
        out = await real_run(call)
        turn_calls.append((call.name, call.arguments, out.result))
        return out
    session._tools.run = recording_run

    lat, lng = town_point(conv.town)
    await session.handle_text(json.dumps({"type": "trip.start", "user_id": f"eval-{conv.id}", "mode": conv.mode}))
    await session.handle_text(json.dumps({"type": "context", "lat": lat, "lng": lng, "speed_kmh": 0, "is_parked": True}))
    sim.offset += 15 * 60                                  # parked a while before they start talking
    seen_results: list[str] = []
    said_before: list[str] = []
    results = []
    try:
        for i, turn in enumerate(conv.turns):
            if turn.car:
                kind, _, frac = turn.car.partition(":")
                pos = session._nav.position
                if kind == "drive" and session._nav.route is not None:
                    pts = session._nav.route.points
                    pos = pts[min(len(pts) - 1, int(len(pts) * float(frac or 0)))]
                speed = 70 if kind == "drive" else 0
                await session.handle_text(json.dumps({"type": "context", "lat": pos[0], "lng": pos[1],
                                                      "speed_kmh": speed, "is_parked": speed == 0}))
                if kind == "park":
                    sim.offset += 20 * 60
            turn_calls.clear()
            start = len(frames)
            t0 = time.monotonic()
            await session.handle_text(json.dumps({"type": "debug.text", "text": turn.text}))
            try:
                await asyncio.wait_for(session.idle(), 150)
            except TimeoutError:
                pass
            wall = time.monotonic() - t0
            new = frames[start:]
            spoken = [f["text"] for f in new if f.get("type") == "utterance.start" and f["text"] not in FILLERS]
            reply = " ".join(spoken).strip()
            stages = next((f.get("stages", {}) for f in new if f.get("type") == "debug.latency"), {})
            seen_results += [json.dumps(r, ensure_ascii=False) for _, _, r in turn_calls]
            verdict = judge(turn, reply, turn_calls, new, seen_results, said_before)
            results.append({"conv": conv.id, "run": run_no, "turn": i, "text": turn.text, "reply": reply,
                            "frames": [{"type": f.get("type")} for f in new if f.get("type") in ("sos.request", "navigate", "phone.action")],
                            "calls": [(n, a) for n, a, _ in turn_calls],
                            "results": [json.dumps(r, ensure_ascii=False) for _, _, r in turn_calls], "fails": verdict, "wall_s": round(wall, 2),
                            "first_sentence_ms": stages.get("first_sentence"), "why": turn.why})
            said_before.append(reply)
            sim.offset += 90                                # the human pause before the next request
    finally:
        await session.close()
        if memdir:
            shutil.rmtree(memdir, ignore_errors=True)
    return results


def call_matches(pattern: str, calls) -> bool:
    return any(re.search(pattern, f"{n}{json.dumps(a, ensure_ascii=False)}", re.I) for n, a, _ in calls)


def expect(e: dict, reply: str, calls, frames, returned: list[str], said_before: list[str]) -> list[str]:
    fails = []
    if e.get("call") and not call_matches(e["call"], calls):
        fails.append("call")
    if e.get("no_call") and call_matches(e["no_call"], calls):
        fails.append("no_call")
    if e.get("no_tool") and calls:
        fails.append("no_tool")
    if e.get("say") and not re.search(e["say"], reply, re.I):
        fails.append("say")
    if e.get("not_say") and re.search(e["not_say"], reply, re.I):
        fails.append("not_say")
    if e.get("ask") and not ("?" in reply or re.search(ASKS, reply)):
        fails.append("ask")
    got = named(reply, returned)
    if e.get("names") and len(got) < e["names"]:
        fails.append(f"names<{e['names']}")
    if e.get("new_names"):
        before = set(named(" ".join(said_before), returned))
        if len([n for n in got if n not in before]) < e["new_names"]:
            fails.append(f"new_names<{e['new_names']}")
    if e.get("max_names") is not None and len(got) > e["max_names"]:
        fails.append(f"names>{e['max_names']}")
    if e.get("frame") and not any(f.get("type") == e["frame"] for f in frames):
        fails.append("frame")
    return fails


FIELDS = ("call", "no_call", "no_tool", "say", "not_say", "ask", "names", "new_names", "max_names", "frame")


def judge(turn: T, reply: str, calls, frames, seen_results: list[str], said_before: list[str]) -> list[str]:
    blob = " ".join(seen_results)
    returned = [n for n in WORLD_NAMES if short(n) in blob.casefold()]
    base = {k: getattr(turn, k) for k in FIELDS}
    fails = expect(base, reply, calls, frames, returned, said_before)
    if turn.alt:
        alts = [expect({**base, **a}, reply, calls, frames, returned, said_before) for a in turn.alt]
        fails = min(alts, key=len)
    # rules every reply keeps
    if not reply or reply in (TOO_SLOW, DIDNT_HEAR):
        if turn.frame is None:
            fails.append("no_answer")
    squash = lambda x: re.sub(r"\W", "", x.casefold())
    # a famous sight named in a trip plan is general knowledge; a shop, hotel or dhaba must come from a search
    invented = [n for n in named(reply, WORLD_NAMES, loose=False) if n not in returned and n not in LANDMARKS and squash(short(n)) not in squash(turn.text)
                and not any(squash(short(n)) in squash(s) for s in said_before)]
    if invented or re.search(NOT_IN_WORLD, reply) and not re.search(NOT_IN_WORLD, turn.text + blob):
        fails.append("invented_place: " + ", ".join(invented or re.findall(NOT_IN_WORLD, reply))[:60])
    rupees = [x for x in re.findall(r"₹\s?([\d,]+)", reply)]
    if any(r.replace(",", "") not in blob.replace(",", "") for r in rupees):
        fails.append("invented_price")
    known = numbers(blob)
    kms = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*(?:km|किलोमीटर)", reply)]
    if any(not any(abs(k - v) <= max(0.6, 0.05 * v) for v in known) for k in kms):
        fails.append("invented_km")
    if re.search(NARRATION, reply):
        fails.append("narration")
    lang = language(turn.text)
    share = devanagari_share(reply)
    if reply and lang == "en" and share > 0.15:
        fails.append("language")
    if len(reply.split()) > (90 if (turn.names or 0) >= 3 or turn.new_names or "joke" in turn.text else 50):
        fails.append("too_long")
    return fails


def rescore(path: str):
    """Score a saved run again with the current checks: no Evon calls."""
    turns = {(c.id, i): t for c in CONVERSATIONS for i, t in enumerate(c.turns)}
    rows = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    seen, said = {}, {}
    for r in rows:
        key = (r["conv"], r.get("run", 0))
        if r["turn"] == 0:
            seen[key], said[key] = [], []
        seen[key] += r.get("results", [])
        calls = [(n, a, None) for n, a in r["calls"]]
        if not r["fails"] or not str(r["fails"][0]).startswith("crash"):
            r["fails"] = judge(turns[(r["conv"], r["turn"])], r["reply"], calls, r.get("frames", []), seen[key],
                               said[key])
        said[key].append(r["reply"])
    report(Path(path).stem, rows, 0)


async def main():
    if sys.argv[1] == "--rescore":
        for path in sys.argv[2:]:
            rescore(path)
        return
    import logging
    logging.basicConfig(level=logging.WARNING)
    for name in ("sam", "httpx", "httpx2", "mem0"):
        logging.getLogger(name).setLevel(logging.ERROR)
    logging.getLogger("sam.turn").setLevel(logging.INFO)   # "early lookups: N used, M not needed"
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    runs = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    only = set(sys.argv[3:])
    convs = [c for c in CONVERSATIONS if not only or c.id in only]
    settings = Settings()
    open_req = OpenRequest(settings.open_model_dir or None)
    llm = OpenAICompatLlm(settings.llm_base_url, settings.llm_api_key, settings.llm_model)
    turn_llm = OpenAICompatLlm(settings.llm_base_url, settings.llm_api_key, settings.llm_model, enable_thinking=True,
                               max_tokens=THINK + 300, thinking_budget=THINK) if THINK else None   # as app.py does
    sem = asyncio.Semaphore(int(os.environ.get("PAR", 6)))
    async with httpx.AsyncClient() as http:
        async def one(conv, k):
            async with sem:
                try:
                    return await run_conversation(conv, http, settings, open_req, llm, k, turn_llm)
                except Exception as e:   # a broken run is a failed run, never a missing one
                    return [{"conv": conv.id, "turn": i, "text": t.text, "reply": "", "calls": [],
                             "fails": [f"crash: {type(e).__name__}: {e}"[:120]], "wall_s": 0,
                             "first_sentence_ms": None, "why": ""} for i, t in enumerate(conv.turns)]
        runs_out = await asyncio.gather(*(one(c, k) for c in convs for k in range(runs)))
    rows = [r for conv_rows in runs_out for r in conv_rows]
    out = Path(os.environ.get("OUT", f"/tmp/research_1/convo_{label}.jsonl"))
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
    report(label, rows, runs)


def report(label, rows, runs):
    by_turn: dict[tuple, list] = {}
    for r in rows:
        by_turn.setdefault((r["conv"], r["turn"]), []).append(r)
    reasons, convs_ok = Counter(), Counter()
    for (conv, i), rs in by_turn.items():
        ok = sum(not r["fails"] for r in rs)
        for r in rs:
            reasons.update(f.split("<")[0].split(">")[0].split(":")[0] for f in r["fails"])
        bad = next((r for r in rs if r["fails"]), None)
        line = f"  {'ok ' if ok == len(rs) else 'BAD'} {conv:22s} {i} {ok}/{len(rs)}  {rs[0]['text'][:48]!r}"
        if bad:
            calls = "; ".join(f"{n}{json.dumps(a, ensure_ascii=False)}" for n, a in bad["calls"])[:110]
            line += f"\n        {','.join(bad['fails'])} | [{calls}] {bad['reply'][:150]!r}"
        print(line)
    n = len(rows)
    passed = sum(not r["fails"] for r in rows)
    walls = sorted(r["wall_s"] for r in rows if r["wall_s"])
    firsts = sorted(r["first_sentence_ms"] for r in rows if r["first_sentence_ms"])
    print(f"\n  failures by kind: {dict(reasons.most_common())}")
    print(f"{label}: turns right {passed}/{n} ({passed / n:.0%}); "
          f"first sentence median {firsts[len(firsts) // 2] / 1000 if firsts else 0:.1f}s, "
          f"90th {firsts[int(len(firsts) * 0.9)] / 1000 if firsts else 0:.1f}s; "
          f"whole turn median {walls[len(walls) // 2] if walls else 0:.1f}s, 90th {walls[int(len(walls) * 0.9)] if walls else 0:.1f}s")


if __name__ == "__main__":
    asyncio.run(main())
