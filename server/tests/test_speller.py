from sam.adapters.base import LlmEvent
from sam.adapters.fake import FakeLlm
from sam.speller import Speller, needs_respelling


def test_romanized_hindi_needs_respelling_but_devanagari_and_english_do_not():
    assert needs_respelling("IndianOil 0.4 km aage hai, ek minute mein.")
    assert needs_respelling("Kal yahan bahut log the.")
    assert not needs_respelling("IndianOil 0.4 km आगे है, एक minute में।")
    assert not needs_respelling("Lassi N Cafe is 0.2 km ahead, 1 minute away.")


async def test_respelling_asks_the_llm_for_spelling_only():
    llm = FakeLlm([[LlmEvent(text="IndianOil 0.4 km आगे है, "), LlmEvent(text="एक minute में।")]])
    out = await Speller(llm).respell("IndianOil 0.4 km aage hai, ek minute mein.")
    assert out == "IndianOil 0.4 km आगे है, एक minute में।"
    assert llm.tools_seen == [[]]
    assert llm.received[0][-1] == {"role": "user", "content": "IndianOil 0.4 km aage hai, ek minute mein."}


async def test_sentences_that_need_nothing_skip_the_llm():
    llm = FakeLlm([])
    assert await Speller(llm).respell("Lassi N Cafe is 0.2 km ahead.") == "Lassi N Cafe is 0.2 km ahead."


class BrokenLlm:
    async def stream(self, messages, tools, tool_choice=None):
        raise RuntimeError("evon down")
        yield


async def test_a_failed_or_odd_respelling_keeps_the_original():
    original = "Mysuru 110 km door hai."
    assert await Speller(BrokenLlm()).respell(original) == original
    assert await Speller(FakeLlm([[LlmEvent(text="")]])).respell(original) == original
    rambling = "मैसूर 110 km दूर है। " * 6                        # far longer than the input: not a respelling
    assert await Speller(FakeLlm([[LlmEvent(text=rambling)]])).respell(original) == original
