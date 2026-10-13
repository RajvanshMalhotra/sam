import asyncio

import pytest

from sam.memory import Mem0Memory, NoMemory, is_sensitive


class FakeMem0:
    """Stands in for mem0.AsyncMemory: the same add/search shapes."""
    def __init__(self, found=(), delay=0.0):
        self.found, self.delay, self.added, self.searched = list(found), delay, [], []

    async def search(self, query, *, top_k=20, filters=None, **kw):
        self.searched.append((query, top_k, filters))
        await asyncio.sleep(self.delay)
        return {"results": [{"id": str(i), "memory": m, "score": 0.9} for i, m in enumerate(self.found)]}

    async def add(self, messages, *, user_id=None, **kw):
        self.added.append((messages, user_id))
        return {"results": []}


async def test_recall_returns_what_mem0_found_for_this_user_only():
    fake = FakeMem0(["Likes masala chai", "Rohan is vegetarian"])
    assert await Mem0Memory(fake).recall("rajvansh", "chai kahan milegi?") == ["Likes masala chai", "Rohan is vegetarian"]
    assert fake.searched == [("chai kahan milegi?", 5, {"user_id": "rajvansh"})]


async def test_slow_recall_is_skipped_so_the_answer_is_never_held_up():
    assert await Mem0Memory(FakeMem0(["x"], delay=1.0), timeout_s=0.05).recall("u", "q") == []


async def test_remember_sends_the_exchange_for_this_user():
    fake = FakeMem0()
    await Mem0Memory(fake).remember("rajvansh", "mujhe masala chai pasand hai", "नोट कर लिया!")
    assert fake.added == [([{"role": "user", "content": "mujhe masala chai pasand hai"},
                            {"role": "assistant", "content": "नोट कर लिया!"}], "rajvansh")]


@pytest.mark.parametrize("text", [
    "mera card number 4111 1111 1111 1111 hai", "OTP 482913 aaya hai", "aadhaar 2345 6789 0123",
    "wifi ka password sam12345 hai", "UPI pin 4321 hai",
])
async def test_sensitive_things_are_never_stored(text):
    assert is_sensitive(text)
    fake = FakeMem0()
    await Mem0Memory(fake).remember("u", text, "ठीक है।")
    assert fake.added == []


@pytest.mark.parametrize("text", ["Mysuru 140 km door hai?", "mera phone 2 baje charge karna", "NH 275 pe hain"])
def test_ordinary_talk_is_not_sensitive(text):
    assert not is_sensitive(text)


async def test_no_memory_remembers_nothing():
    m = NoMemory()
    await m.remember("u", "a", "b")
    assert await m.recall("u", "a") == []


def test_memory_is_off_unless_enabled():
    from sam.app import memory_from
    from sam.config import Settings
    assert isinstance(memory_from(Settings(_env_file=None)), NoMemory)


def test_enabled_memory_builds_a_local_mem0(tmp_path):
    from sam.app import memory_from
    from sam.config import Settings
    m = memory_from(Settings(_env_file=None, memory_enabled=True, memory_path=str(tmp_path / "mem")))
    assert isinstance(m, Mem0Memory)
    assert (tmp_path / "mem").exists()
