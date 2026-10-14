"""Evon writes what people say to Sam, as Prisma transcribes it, with the points where they pause mid-thought.
    python eou_gen.py out.jsonl N"""
import asyncio, json, random, re, sys
from openai import AsyncOpenAI

c = AsyncOpenAI(base_url="http://localhost:8000/v1", api_key="x")
TOPICS = ["navigation to a city or landmark", "food, dhabas, a specific dish or chain", "chai, coffee, snacks", "washroom, fuel, ATM, mechanic, hospital",
          "places worth visiting, peaceful or scenic spots, sunsets, hills", "weather, cricket score, news", "asking about time or distance left",
          "remembering or forgetting personal facts", "switching modes (date, trip, simple)", "a reminder before a place", "small talk, jokes, mood, boredom",
          "complaining about traffic or roads", "a story about a past trip, then a question", "planning tomorrow's trip with friends", "music or calling someone",
          "telling likes and dislikes about food", "a friend's birthday or anniversary", "safety: sleepy, accident, car trouble", "asking Sam's opinion",
          "a long rambling request with fillers like yaar, matlab, you know, umm"]
STYLES = ["mostly Hindi in Latin letters", "Hinglish, half English", "mostly English with Indian phrasing", "very casual with lots of fillers",
          "short and direct", "long, rambling, with a story first"]
PROMPT = """Write {n} different things a driver or passenger might say aloud to Sam, a voice assistant in their car in India.
Topic: {topic}. Style: {style}.
Write them exactly as a speech-to-text system transcribes Hinglish: Latin letters only, lowercase, no punctuation,
casual spellings (hai, nahi, kya, achha, batao, yaar), sometimes a misheard word. Mix lengths: a few 2-5 words,
most 8-30 words.

For each, list "pauses": exact word-for-word beginnings of the sentence where the speaker stops to think and a
listener can tell MORE IS COMING: after a dangling toh / aur / ki / ke / jahan / jo / ya / matlab / lekin / agar,
in the middle of a phrase ("koi achha sa", "mujhe ek", "woh wali"), after a filler ("yaar", "you know", "umm"),
or before the key word. Give 2 or 3 pauses for long sentences, spread through it, not only at the start.
A pause must never be a complete request or statement by itself.
If a beginning IS a complete request or statement that the speaker then extends, put it in "complete_prefixes".
Short complete sentences have no pauses.

Examples:
{{"text": "yaar kal hum log manali ja rahe hain toh raaste mein koi achha sa cafe batao jahan parking mil jaaye", "pauses": ["yaar kal hum log manali ja rahe hain toh", "yaar kal hum log manali ja rahe hain toh raaste mein koi achha sa", "yaar kal hum log manali ja rahe hain toh raaste mein koi achha sa cafe batao jahan"], "complete_prefixes": ["yaar kal hum log manali ja rahe hain"]}}
{{"text": "petrol kitna bacha hai", "pauses": [], "complete_prefixes": []}}
{{"text": "mujhe na woh wali jagah dikhani hai jo pichli baar dekhi thi", "pauses": ["mujhe na", "mujhe na woh wali", "mujhe na woh wali jagah dikhani hai jo"], "complete_prefixes": []}}
{{"text": "so basically i want something light because we ate a lot at lunch", "pauses": ["so basically", "so basically i want something light because"], "complete_prefixes": ["so basically i want something light"]}}

Answer as JSON lines only, one object per line:
{{"text": "...", "pauses": ["..."], "complete_prefixes": []}}"""

async def batch(sem, out, seen):
    async with sem:
        topic, style, n = random.choice(TOPICS), random.choice(STYLES), 8
        try:
            r = await c.chat.completions.create(model="model", temperature=1.0, top_p=0.95, max_tokens=2500,
                messages=[{"role": "user", "content": PROMPT.format(n=n, topic=topic, style=style)}],
                extra_body={"chat_template_kwargs": {"enable_thinking": False}})
        except Exception as e:
            print("fail", e); return
        for line in r.choices[0].message.content.splitlines():
            line = line.strip().strip(",")
            if not line.startswith("{"): continue
            try: o = json.loads(line)
            except ValueError: continue
            text = " ".join(re.sub(r"[^\w\s']", " ", str(o.get("text", "")).lower()).split())
            if len(text.split()) < 1 or text in seen: continue
            seen.add(text)
            words = text.split()
            def ok_prefix(p):
                p = " ".join(re.sub(r"[^\w\s']", " ", str(p).lower()).split()).split()
                return p and len(p) < len(words) and words[:len(p)] == p
            pauses = [" ".join(p) for p in ([" ".join(re.sub(r"[^\w\s']", " ", str(x).lower()).split()).split() for x in o.get("pauses", [])]) if ok_prefix(" ".join(p))]
            comp = [" ".join(p) for p in ([" ".join(re.sub(r"[^\w\s']", " ", str(x).lower()).split()).split() for x in o.get("complete_prefixes", [])]) if ok_prefix(" ".join(p))]
            out.write(json.dumps({"text": text, "pauses": pauses, "complete_prefixes": comp, "topic": topic, "style": style}, ensure_ascii=False) + "\n")
        out.flush()

async def main():
    path, n = sys.argv[1], int(sys.argv[2])
    sem, seen = asyncio.Semaphore(24), set()
    with open(path, "a") as out:
        await asyncio.gather(*(batch(sem, out, seen) for _ in range(n // 8)))

asyncio.run(main())
