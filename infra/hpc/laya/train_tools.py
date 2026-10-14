"""Laya as Sam's tool picker: zero-shot vs fine-tuned on topic-labelled requests; same test lines as tool_eval.py.
    python laya_tools.py build|train|eval [checkpoint]"""
import json, re, sys
from collections import Counter
sys.path.insert(0, "/tmp/research_1")   # real_turns.py and route_set.py (the test lines) live there, not in the repo

CRITERIA = {
    "nav": "start navigation: they say where they are going or ask to be taken somewhere",
    "places": "road services near the car or on the route: fuel, washroom, ATM, hospital, mechanic, hotel, dhaba on the highway",
    "food": "something to eat or drink now: a dish, cuisine, restaurant, cafe, chai",
    "sights": "places worth visiting or exploring: scenic, peaceful, sunset, thrilling, fun, temples, lakes, hills",
    "add": "add a place already suggested as a stop, after they agree",
    "remind": "remind them shortly before they reach a named place",
    "recall": "tell them what Sam remembers about them",
    "forget": "forget something Sam remembers about them",
    "status": "time or distance left on the current trip",
    "mode": "switch Sam's mode: simple, trip or date",
    "web": "look something up online: news, scores, weather, prices, facts, or recommendations about another city",
    "none": "no lookup: small talk, thanks, jokes, reactions, telling a preference, or something Sam cannot do",
}
Q = {"tool": {"type": "choice", "instructions": "A driver said this to Sam, a voice co-passenger in the car. Which one thing should Sam do first?",
              "criteria": CRITERIA}}
TOPIC = {"navigation to a city or landmark": "nav", "food, dhabas, a specific dish or chain": "food", "chai, coffee, snacks": "food",
         "washroom, fuel, ATM, mechanic, hospital": "places", "places worth visiting, peaceful or scenic spots, sunsets, hills": "sights",
         "weather, cricket score, news": "web", "asking about time or distance left": "status", "switching modes (date, trip, simple)": "mode",
         "a reminder before a place": "remind", "small talk, jokes, mood, boredom": "none", "complaining about traffic or roads": "none",
         "music or calling someone": "none", "telling likes and dislikes about food": "none", "a friend's birthday or anniversary": "none",
         "asking Sam's opinion": "none"}
SIGHT_WEB = {"morni hills mein dekhne layak kya hai", "kurukshetra ke paas hill station batao", "chandigarh mein ghoomne ki jagah"}


def test_lines():
    from real_turns import REAL
    from route_set import R
    return [(t, l, "real") for t, l in REAL] + [(t, ("web|sights" if t in SIGHT_WEB else l), "hand") for t, l in R]

def build():
    rows, counts = [], Counter()
    test = {t for t, _, _ in test_lines()}
    for line in open("/tmp/research_1/eou_gen.jsonl"):
        o = json.loads(line)
        label = TOPIC.get(o["topic"])
        if o["topic"] == "remembering or forgetting personal facts":
            label = "forget" if re.search(r"bhool|bhul|forget|delete|mita|hata", o["text"]) else "recall"
        if not label or o["text"] in test:
            continue
        rows.append({"state": o["text"], "questions": Q, "expected": {"tool": label}}); counts[label] += 1
    with open("/tmp/research_1/laya_tools_train.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("training rows", len(rows), dict(counts))

def evaluate(ckpt):
    from laya import Router, load
    if ckpt in ("router", "multilingual", "english"):
        r = Router()
        predict = lambda t: r.predict(t, Q, **({} if ckpt == "router" else {"model": ckpt}))
    else:
        agent = load(ckpt)
        predict = lambda t: agent.predict(t, Q)
    score, picks = Counter(), {}
    for t, ok, src in test_lines():
        a = predict(t)["answers"]["tool"]
        picks[t] = (a["choice"], round(a.get("answer_confidence", a.get("confidence", 0)), 2))
        score[src, "ok"] += a["choice"] in ok.split("|"); score[src, "n"] += 1
    json.dump(picks, open(f"/tmp/research_1/laya_picks_{ckpt.replace('/', '_')}.json", "w"))
    for src in ("real", "hand"):
        print(f"Laya[{ckpt}] {src}: {score[src, 'ok']}/{score[src, 'n']} ({score[src, 'ok'] / score[src, 'n']:.0%})")

def train(base):
    from laya.train import TrainConfig, finetune
    print(finetune("/tmp/research_1/laya_tools_train.jsonl", base, "/tmp/research_1/laya_tools_ft",
                   TrainConfig(epochs=3, micro_batch=8, grad_accum=4, loss="soft-ce", shuffle_options=("choice",),
                               amp=True, gradient_checkpointing=True)))

if __name__ == "__main__":
    {"build": lambda: build(), "eval": lambda: evaluate(sys.argv[2]), "train": lambda: train(sys.argv[2])}[sys.argv[1]]()
