"""Has the user finished, or paused mid-thought? The word rule, plus the learned check when it's installed."""
from pathlib import Path

import pytest

from sam.endpointing import TurnEnd


async def test_without_the_model_the_word_rule_decides():
    ends = TurnEnd(None)
    assert await ends.unfinished("yaar main delhi ja raha hoon toh") and not await ends.unfinished("chai kahan milegi")


async def test_the_model_only_adds_holds_it_is_sure_about():
    # measured: rule OR model<0.1 held 36/40 unfinished vs the rule's 31, and answered every finished one the rule did
    scores = {"mujhe ek": 0.03, "kya tum mujhe": 0.08, "chai kahan milegi": 0.95, "pehle toh": 0.6, "bas karo": 0.15}
    ends = TurnEnd(None, scorer=lambda t: scores[t])
    assert await ends.unfinished("mujhe ek") and await ends.unfinished("kya tum mujhe")
    assert await ends.unfinished("pehle toh")                       # the rule holds it whatever the model says
    assert not await ends.unfinished("chai kahan milegi") and not await ends.unfinished("bas karo")


async def test_a_model_failure_falls_back_to_the_rule():
    def broken(t):
        raise RuntimeError("onnx")
    ends = TurnEnd(None, scorer=broken)
    assert not await ends.unfinished("mujhe ek kaam")
    assert await ends.unfinished("delhi ja raha hoon aur")


MODEL = Path("/tmp/research_1/eou_onnx")


@pytest.mark.live
@pytest.mark.skipif(not (MODEL / "model.onnx").exists(), reason="the trained model lives on the HPC")
async def test_the_trained_model_on_a_few_lines():
    ends = TurnEnd(MODEL)
    assert ends.p_finished("aaj india ka match hai kya") > 0.5
    assert await ends.unfinished("chandigarh ke raaste mein koi aisa dhaba jahan")


async def test_a_sure_model_overrules_the_rule_on_weak_endings_only():
    # "kal mausam kaisa rahega shimla mein" ends on "mein" but is a whole question (model 0.89); "…toh" never is
    scores = {"kal mausam kaisa rahega shimla mein": 0.89, "raaste mein": 0.3, "delhi ja raha hoon toh": 0.95}
    ends = TurnEnd(None, scorer=lambda t: scores[t])
    assert not await ends.unfinished("kal mausam kaisa rahega shimla mein")
    assert await ends.unfinished("raaste mein") and await ends.unfinished("delhi ja raha hoon toh")


async def test_jahan_pe_is_still_mid_thought():
    # a real transcript: "...aisi achchhi jagah jaana hai jahaan pe" was answered half-way (2026-10-14)
    assert await TurnEnd(None).unfinished("mujhe aur aisi achchhi jagah jaana hai jahaan pe")
