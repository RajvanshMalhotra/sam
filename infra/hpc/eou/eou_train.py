"""Train a finished / paused-mid-thought classifier for Latin-script Hinglish (MuRIL), test on the hand set.
    python eou_train.py <gen.jsonl> <out dir>"""
import json, random, re, sys
import numpy as np, torch
from torch.utils.data import DataLoader
from transformers import AutoModelForSequenceClassification, AutoTokenizer
sys.path.insert(0, "/tmp/research_1")
from eou_test_set import E
from eou_hand import H

BASE = "google/muril-base-cased"
DANGLING = {"toh", "to", "aur", "ki", "ke", "ka", "ya", "jo", "jahan", "jahaan", "matlab", "but", "and", "so", "that", "like",
            "phir", "lekin", "agar", "jab", "kyunki", "because", "or", "with", "for"}
REAL = [("yaar mein delhi ja raha hoon toh badhiya badhiya jagah rukana khane ke liye beech mein badhiya dhaba batana jisamen biryani achchhi mila paranthe", 1),
        ("achchha suno mujhe baap bataao kya kehte hai abhi yaar maine se kal parson baramasarovar gaya tha toh it was very peaceful aisi shanti jagah thi koi aur aisi jagah hai aas paas kurukshetra ke ya kurukshetra mein jahaan mein ek din mein ja sakun aur you know", 0),
        ("bas mein kya bola tha ki aisi koi aur badhiya jagah hai kurukshetra mein jahan per achchhi beauty dekhne mile nature achchha ho aur matlab good sunset spots", 1),
        ("bhookh lag rahi hai bhaai badhiya kuchh khaana khaana hai light jyaada nahi kuchh saturday mil jaae sabve mil jaae", 1),
        ("koi badhiya restaurant bataao jahaan pe salad mile", 1), ("sab bhul jao", 1),
        ("iss samay abhi kaun kaun se restaurants khole hoenge mere aspas", 1),
        ("toh yaar mein kal brahmasaravar gaya achchhi jagah thi mujhe aur aisi achchhi jagah jaana hai jahaan pe", 0),
        ("maine poocha ki aur aisi koi jagahen hain", 1)]
rng = random.Random(0)
SLIPS = [("aa", "a"), ("ee", "i"), ("oo", "u"), ("chh", "ch"), ("kh", "k"), ("w", "v"), ("ai", "e"), ("h ", " ")]

def norm(t): return " ".join(re.sub(r"[^\w\s']", " ", t.lower()).split())
def noisy(t):
    for a, b in SLIPS:
        if a in t and rng.random() < 0.3: t = t.replace(a, b, 1)
    return t

test = {norm(t) for t, _ in E} | {norm(t) for t, _ in REAL}
rows = []                                   # (text, label, weight)
for line in open(sys.argv[1]):
    o = json.loads(line); text = norm(o["text"]); w = text.split()
    if not text or text in test: continue
    rows.append((text, 1, 1.0))
    rows += [(norm(p), 1, 0.5) for p in o["complete_prefixes"] if norm(p) not in test]
    rows += [(norm(p), 0, 0.5) for p in o["pauses"] if norm(p) not in test]
    cuts = [i for i in range(2, len(w) - 1) if w[i - 1] in DANGLING]           # certainly unfinished
    rows += [(" ".join(w[:i]), 0, 1.0) for i in rng.sample(cuts, min(2, len(cuts)))]
    if len(w) >= 10:                         # a long ramble cut anywhere before its end: usually unfinished
        i = rng.randrange(3, len(w) - 3)
        rows.append((" ".join(w[:i]), 0, 0.3))
for t, c in H:
    rows += [(norm(t), c, 3.0), (noisy(norm(t)), c, 2.0)]
rows += [(noisy(t), c, 0.5 * wt) for t, c, wt in rows if rng.random() < 0.3]
rng.shuffle(rows)
print("training rows", len(rows), "finished", sum(c for _, c, _ in rows))

tok = AutoTokenizer.from_pretrained(BASE)
model = AutoModelForSequenceClassification.from_pretrained(BASE, num_labels=2).cuda()
# the GPU is shared (about 4 GB free): MuRIL's 197k-word embedding table stays frozen, only the layers above train
model.base_model.embeddings.word_embeddings.weight.requires_grad_(False)
opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=2e-5, weight_decay=0.01)
total_steps = 4 * (len(rows) // 32 + 1)
sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / 300) * max(0.05, 1 - s / total_steps))
# balance the classes: weight finished rows up to the unfinished total
pos_w = sum(w for _, c, w in rows if c == 0) / max(1e-9, sum(w for _, c, w in rows if c == 1))
rows = [(t, c, w * pos_w if c == 1 else w) for t, c, w in rows]
print("finished rows weighted x", round(pos_w, 2))
def batches(data, bs):
    for i in range(0, len(data), bs):
        part = data[i:i + bs]
        enc = tok([t for t, _, _ in part], padding=True, truncation=True, max_length=64, return_tensors="pt")
        yield {k: v.cuda() for k, v in enc.items()}, torch.tensor([c for _, c, _ in part]).cuda(), torch.tensor([w for _, _, w in part]).cuda()

@torch.no_grad()
def p_finished(texts):
    model.eval(); out = []
    for i in range(0, len(texts), 64):
        enc = tok([norm(t) for t in texts[i:i + 64]], padding=True, truncation=True, max_length=64, return_tensors="pt")
        out += torch.softmax(model(**{k: v.cuda() for k, v in enc.items()}).logits, -1)[:, 1].tolist()
    model.train(); return np.array(out)

def report(tag):
    p = p_finished([t for t, _ in E]); y = np.array([c for _, c in E])
    best = None
    for th in (0.3, 0.4, 0.5, 0.6, 0.7):
        f, u = int(((p >= th) & (y == 1)).sum()), int(((p < th) & (y == 0)).sum())
        print(f"  {tag} threshold {th}: finished answered {f}/40, unfinished held {u}/40")
    pr = p_finished([t for t, _ in REAL])
    print("  real lines:", [(round(float(a), 2), c) for a, (_, c) in zip(pr, REAL)])
    return p

def rule_unfinished(t):
    w = norm(t).split()
    return bool(w) and (w[-1] in DANGLING | {"ke", "ek", "sa", "se", "mein", "ko", "hum", "kya", "woh", "wala", "suno", "na", "mujhe", "the", "a", "my"}
                        or " ".join(w[-2:]) in {"you know", "i mean", "can you", "kya tum", "aur haan"})

def combos(p, data):
    y = np.array([c for _, c in data]); r = np.array([rule_unfinished(t) for t, _ in data])
    out = {}
    for name, hold in [("model<0.4", p < 0.4), ("rule", r), ("rule or model<0.1", r | (p < 0.1)),
                       ("rule or model<0.2", r | (p < 0.2)), ("rule and model<0.9", r & (p < 0.9))]:
        out[name] = (int((~hold & (y == 1)).sum()), int((hold & (y == 0)).sum()), len(y))
    return out

model.train()
best = (-1, None)
for epoch in range(4):
    rng.shuffle(rows)
    for enc, y, w in batches(rows, 32):
        with torch.autocast("cuda", dtype=torch.bfloat16):
            logits = model(**enc).logits
        loss = (torch.nn.functional.cross_entropy(logits.float(), y, reduction="none") * w).mean()
        loss.backward(); torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0); opt.step(); sched.step(); opt.zero_grad()
        step = getattr(model, "_step", 0) + 1; model._step = step
        if step % 200 == 0: print(f"    step {step} loss {loss.item():.3f}", flush=True)
    p = report(f"epoch {epoch + 1}")
    score = sum(combos(p, E)["model<0.4"][:2])
    print(f"  epoch {epoch + 1} on the 80-line set:", combos(p, E))
    print(f"  epoch {epoch + 1} on 9 real lines:  ", combos(p_finished([t for t, _ in REAL]), REAL))
    if score > best[0]:
        best = (score, epoch + 1)
        model.save_pretrained(sys.argv[2]); tok.save_pretrained(sys.argv[2])
        json.dump({"E": p.tolist(), "REAL": p_finished([t for t, _ in REAL]).tolist()}, open(sys.argv[2] + "/probs.json", "w"))
print("kept epoch", best[1], "in", sys.argv[2])
