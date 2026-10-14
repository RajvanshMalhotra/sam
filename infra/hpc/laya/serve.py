"""Laya's quick read of a request, for Sam (server/sam/hint.py): which first tool it looks like, as a hint.

Fine-tuned by train_tools.py on ~2,500 topic-labelled requests. Run in the Laya venv on the HPC:
    LAYA_CKPT=$SAM_LARGE/laya_tools_ft laya-venv/bin/python -m uvicorn serve:app --port 8002   (from this folder)
"""
import os

from fastapi import FastAPI
from laya import load
from pydantic import BaseModel

from train_tools import Q

app = FastAPI()
agent = load(os.environ.get("LAYA_CKPT", "/tmp/research_1/laya_tools_ft"))


class Ask(BaseModel):
    text: str


@app.post("/hint")
def hint(ask: Ask) -> dict:
    a = agent.predict(ask.text, Q)["answers"]["tool"]
    return {"choice": a["choice"], "confidence": round(float(a.get("answer_confidence", 0.0)), 3)}
