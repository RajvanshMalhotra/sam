"""The few seconds after Sam speaks: the mic takes whatever is said, without "Hey Sam". Should Sam answer it, or was
the user done, or was it not meant for Sam at all? Hand-written moments, each with Sam's last line.
    cd server && uv run python evals/followup.py [samples]"""
import asyncio
import os
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sam.adapters.openai_compat import OpenAICompatLlm   # noqa: E402
from sam.config import Settings                          # noqa: E402
from sam.hearing import follow_up_verdict                # noqa: E402

STATEMENT = "Nidhivan Sarovar Portico 4.4 rating, Banke Bihari मंदिर के पास है।"
ASK_KIND = "कुछ खाने का मन है या कहीं घूमने का?"
ASK_BOOKING = "कितने लोग हैं और कब check-in करना है?"
ASK_WHO = "दो नाम मिले: Rahul Gupta, Rahul Sharma। किसे call करूँ?"
ROUTE = "Chandigarh का रास्ता Maps में खोल दिया, 245 km, लगभग 4 घंटे।"
SONG = "Arijit Singh चला रही हूँ।"
CAFE = "Cafe Sandoz 0.3 km दूर है, rating 4.8, अभी खुला है।"
WEATHER = "Shimla में कल 9 से 17 degree, दोपहर बाद बारिश।"
EN = "India Gate is 2 km away, rating 4.6."
ANYTHING_ELSE = "हो गया। और कुछ चाहिए?"
JOKE = "Teacher: homework kahan hai? Student: ghar pe aaram kar raha hai। एक और सुनाऊँ?"

CASES = [  # (Sam's last line, what the mic heard, answer | done | ignore)
    (STATEMENT, "aur koi sasta wala", "answer"), (STATEMENT, "kitni door hai wahan se", "answer"),
    (STATEMENT, "theek hai wahi book kar do", "answer"), (STATEMENT, "nahi nahi doosra wala", "answer"),
    (ASK_KIND, "khane ka", "answer"), (ASK_KIND, "haan khane ka mann hai", "answer"), (ASK_KIND, "ghoomne", "answer"),
    (ASK_BOOKING, "do log kal shaam", "answer"), (ASK_BOOKING, "hum chaar hain", "answer"),
    (ASK_WHO, "sharma", "answer"), (ASK_WHO, "pehle wale ko", "answer"),
    (CAFE, "wahan chalo", "answer"), (CAFE, "aur paas mein koi", "answer"),
    (ROUTE, "raaste mein accha dhaba aaye toh batana", "answer"), (ROUTE, "kitne toll padenge", "answer"),
    (SONG, "agla gaana", "answer"), (SONG, "nahi ye nahi kuch punjabi lagao", "answer"),
    (WEATHER, "aur parson ka", "answer"), (EN, "is it open right now", "answer"), (EN, "take me there", "answer"),
    (STATEMENT, "theek hai", "done"), (STATEMENT, "ok thanks", "done"), (CAFE, "cool", "done"),
    (ROUTE, "bas itna hi", "done"), (ROUTE, "perfect", "done"), (SONG, "badhiya", "done"), (SONG, "thank you sam", "done"),
    (WEATHER, "accha", "done"), (WEATHER, "haan theek hai", "done"), (CAFE, "ok", "done"),
    (ANYTHING_ELSE, "nahi bas thanks", "done"), (ANYTHING_ELSE, "nahi kuch nahi", "done"), (EN, "that's all", "done"),
    (EN, "great thanks", "done"), (STATEMENT, "hmm", "done"),
    (ROUTE, "haan mummy bas pahunch raha hoon aadhe ghante mein", "ignore"), (CAFE, "arre left lo left", "ignore"),
    (SONG, "tum hi ho ab tum hi ho", "ignore"), (WEATHER, "beta seat belt lagao", "ignore"),
    (STATEMENT, "tu chup kar yaar tujhe kuch nahi pata", "ignore"), (ROUTE, "haan bhai bol kya hua", "ignore"),
    (SONG, "mujhe nahi pata tu dekh le", "ignore"), (EN, "yeah I'll call you back in five", "ignore"),
    (CAFE, "uh", "ignore"), (ROUTE, "aaj traffic bahut hai bhai bahut", "ignore"),
    (STATEMENT, "mummy ne bola tha jaldi aana", "ignore"), (ANYTHING_ELSE, "papa aap kuch khaoge", "ignore"),
    # after an offer to go on (2026-10-21): yes is a request, a laugh or no is the end
    (JOKE, "haan sunao", "answer"), (JOKE, "haan", "answer"), (JOKE, "ek aur", "answer"),
    (JOKE, "koi riddle sunao ab", "answer"), (JOKE, "nahi bas", "done"), (JOKE, "hahaha", "done"),
    (JOKE, "nahi abhi nahi", "done"), (JOKE, "bhai sun isne kya joke maara", "ignore"),
]

# written after the judge's wording, none of these phrasings in it: the measure that counts
HELD_OUT = [
    (STATEMENT, "isse thoda sasta koi hai kya", "answer"), (STATEMENT, "parking milegi wahan", "answer"),
    (ASK_KIND, "dono chalega pehle khaana", "answer"), (ASK_BOOKING, "teen log parson tak", "answer"),
    (ASK_WHO, "gupta ko lagao", "answer"), (CAFE, "nahi koi aur dikhao jo khula ho", "answer"),
    (ROUTE, "beech mein chai ke liye rukna hai", "answer"), (SONG, "volume badhao thoda", "answer"),
    (WEATHER, "toh jacket le lun kya", "answer"), (EN, "how far is the next one", "answer"),
    (STATEMENT, "sahi hai", "done"), (CAFE, "chalo dekhte hain", "done"), (ROUTE, "ho gaya thanks yaar", "done"),
    (SONG, "haan mast", "done"), (WEATHER, "ohh accha", "done"), (ANYTHING_ELSE, "nahi abhi ke liye itna hi", "done"),
    (EN, "okay cool thanks", "done"), (EN, "got it", "done"),
    (ROUTE, "haan papa bas nikal gaye hain", "ignore"), (CAFE, "bhai tu bhi kuch le lena", "ignore"),
    (SONG, "o mere dil ke chain", "ignore"), (WEATHER, "gaadi dheere chala na", "ignore"),
    (STATEMENT, "achha sun na kal office mein kya hua", "ignore"), (EN, "no mom I'm fine we're almost there", "ignore"),
    (JOKE, "haan haan ek aur", "answer"), (JOKE, "chalo sunao", "answer"), (JOKE, "ha ha mast tha bas", "done"),
    (JOKE, "papa suno kya bola isne", "ignore"),
]


async def main(n: int):
    s = Settings()
    budget = int(os.environ.get("THINK", 256))
    llm = OpenAICompatLlm(s.llm_base_url, s.llm_api_key, s.llm_model, enable_thinking=budget > 0,
                          max_tokens=budget + 30, thinking_budget=budget or None)
    t0 = time.monotonic()
    sem = asyncio.Semaphore(12)          # as in a car: one at a time; 12 keeps the run short without timeouts

    async def one(sam, heard):
        async with sem:
            return await follow_up_verdict(llm, sam, heard)
    cases = HELD_OUT if os.environ.get("HELD") else CASES
    got = await asyncio.gather(*(one(sam, heard) for sam, heard, _ in cases for _ in range(n)))
    per, wrong = Counter(), []
    for i, (sam, heard, want) in enumerate(cases):
        votes = got[i * n:(i + 1) * n]
        per[want, "n"] += n
        per[want, "ok"] += sum(v == want for v in votes)
        if any(v != want for v in votes):
            wrong.append(f"   {want:6s} got {Counter(votes).most_common()}  {heard!r}  (after {sam[:40]!r})")
    print("\n".join(wrong))
    for want in ("answer", "done", "ignore"):
        print(f"{want:6s}: {per[want, 'ok']}/{per[want, 'n']}")
    answered_wrongly = sum(v == "answer" for i, (_, _, w) in enumerate(cases) if w != "answer"
                           for v in got[i * n:(i + 1) * n])
    missed = sum(v != "answer" for i, (_, _, w) in enumerate(cases) if w == "answer" for v in got[i * n:(i + 1) * n])
    print(f"real requests dropped: {missed}/{per['answer', 'n']}; done or side talk answered: {answered_wrongly}/"
          f"{per['done', 'n'] + per['ignore', 'n']}; {time.monotonic() - t0:.1f}s for {len(got)} at once")

asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 3))
