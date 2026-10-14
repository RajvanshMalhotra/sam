import asyncio

import pytest

from sam.memory import Mem0Memory, NoMemory, forgets_everything, is_sensitive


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


async def test_remember_sends_only_the_users_words_for_this_user():
    # Sam's replies stay out: Mem0 would store "User was recommended Suraj Dhaba" as a fact about them
    fake = FakeMem0()
    await Mem0Memory(fake).remember("rajvansh", "mujhe masala chai pasand hai")
    assert fake.added == [([{"role": "user", "content": "mujhe masala chai pasand hai"}], "rajvansh")]


@pytest.mark.parametrize("text", [
    "mera card number 4111 1111 1111 1111 hai", "OTP 482913 aaya hai", "aadhaar 2345 6789 0123",
    "wifi ka password sam12345 hai", "UPI pin 4321 hai",
])
async def test_sensitive_things_are_never_stored(text):
    assert is_sensitive(text)
    fake = FakeMem0()
    await Mem0Memory(fake).remember("u", text)
    assert fake.added == []


@pytest.mark.parametrize("text", ["Mysuru 140 km door hai?", "mera phone 2 baje charge karna", "NH 275 pe hain"])
def test_ordinary_talk_is_not_sensitive(text):
    assert not is_sensitive(text)


async def test_no_memory_remembers_nothing():
    m = NoMemory()
    await m.remember("u", "a")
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


# ---- only trip-relevant facts survive ------------------------------------------------

from sam.memory import TRIP_ONLY, keep_fact


class ExtractingMem0(FakeMem0):
    """Mem0 whose LLM extracted these facts from the exchange."""
    def __init__(self, extracted, stored=()):
        super().__init__(stored)
        self.extracted, self.deleted, self.add_kwargs = extracted, [], []

    async def add(self, messages, *, user_id=None, **kw):
        self.added.append((messages, user_id))
        self.add_kwargs.append(kw)
        return {"results": [{"id": f"m{i}", "memory": f, "event": "ADD"} for i, f in enumerate(self.extracted)]}

    async def delete(self, memory_id):
        self.deleted.append(memory_id)

    async def get_all(self, *, filters=None, top_k=20, **kw):
        return {"results": [{"id": f"s{i}", "memory": m} for i, m in enumerate(self.found)]}

    async def delete_all(self, user_id=None, **kw):
        self.deleted.append(f"all:{user_id}")


@pytest.mark.parametrize("fact", [
    "Likes masala chai", "Prefers a break every two hours", "Rohan is vegetarian", "Priya gets car-sick on hills",
    "Often drives to Mysuru", "Wife's birthday is 14 November",
])
def test_trip_facts_are_kept(fact):
    assert keep_fact(fact)


@pytest.mark.parametrize("fact", [
    "Favourite colour is blue", "User is 24 years old", "Card number ends in 1111", "Has an HDFC bank account",
    "Phone number is 9876543210", "Email is raj@example.com", "PAN is ABCDE1234F", "Salary is 12 lakh",
    "Wifi password is sam123", "Earns well",
])
def test_everything_else_is_dropped(fact):
    assert not keep_fact(fact)


async def test_facts_the_extractor_should_not_have_kept_are_deleted_at_once():
    fake = ExtractingMem0(["Likes masala chai", "Favourite colour is blue", "User is 24 years old"])
    await Mem0Memory(fake).remember("u", "masala chai pasand hai, aur blue mera fav colour hai, 24 ka hoon")
    assert fake.deleted == ["m1", "m2"]
    assert "expiration_date" in fake.add_kwargs[0]           # facts expire unless they stay useful


async def test_recall_never_returns_a_blocked_fact_even_if_one_slipped_in():
    fake = FakeMem0(["Likes masala chai", "Card number ends in 1111"])
    assert await Mem0Memory(fake).recall("u", "chai?") == ["Likes masala chai"]


async def test_the_user_can_see_and_erase_what_sam_remembers():
    fake = ExtractingMem0([], stored=["Likes masala chai", "Rohan is vegetarian"])
    mem = Mem0Memory(fake)
    assert await mem.list("u") == [("s0", "Likes masala chai"), ("s1", "Rohan is vegetarian")]
    await mem.forget("u", "s1")
    await mem.forget("u")
    assert fake.deleted == ["s1", "all:u"]


def test_extractor_is_told_to_keep_only_trip_facts_and_no_history_copy_is_written(tmp_path, monkeypatch):
    import mem0
    captured = {}
    monkeypatch.setattr(mem0.AsyncMemory, "from_config", classmethod(lambda cls, c: captured.update(c) or object()))
    Mem0Memory.create(llm_base_url="http://x/v1", llm_api_key="k", llm_model="m", embed_base_url="http://e/v1",
                      embed_model="bge", embed_dims=1024, path=str(tmp_path))
    assert captured["custom_instructions"] == TRIP_ONLY
    assert captured["history_db_path"] == ":memory:"


def test_extractor_has_room_to_think_before_it_writes_the_facts(tmp_path, monkeypatch):
    import mem0
    captured = {}
    monkeypatch.setattr(mem0.AsyncMemory, "from_config", classmethod(lambda cls, c: captured.update(c) or object()))
    Mem0Memory.create(llm_base_url="http://x/v1", llm_api_key="k", llm_model="m", embed_base_url="http://e/v1",
                      embed_model="bge", embed_dims=1024, path=str(tmp_path))
    assert captured["llm"]["config"]["max_tokens"] >= 4000


def test_embedder_never_asks_vllm_for_a_dimension_bge_m3_cannot_truncate_to(tmp_path, monkeypatch):
    # Mem0 sends `dimensions` whenever the embedder has embedding_dims; vLLM answers 400 for bge-m3.
    import mem0
    captured = {}
    monkeypatch.setattr(mem0.AsyncMemory, "from_config", classmethod(lambda cls, c: captured.update(c) or object()))
    Mem0Memory.create(llm_base_url="http://x/v1", llm_api_key="k", llm_model="m", embed_base_url="http://e/v1",
                      embed_model="bge", embed_dims=1024, path=str(tmp_path))
    assert "embedding_dims" not in captured["embedder"]["config"]
    assert captured["vector_store"]["config"]["embedding_model_dims"] == 1024


# ---- the user's control, through Sam ------------------------------------------------

async def test_sam_can_tell_the_user_what_it_remembers_and_forget_on_request():
    from sam.adapters.base import ToolCall
    from sam.tools import ToolBox
    fake = ExtractingMem0([], stored=["Likes masala chai", "Rohan is vegetarian"])
    box = ToolBox(navigator=None, memory=Mem0Memory(fake), user=lambda: "u")
    listed = await box.run(ToolCall("c1", "what_i_remember", {}))
    assert listed.result == {"memories": [{"id": "s0", "fact": "Likes masala chai"},
                                          {"id": "s1", "fact": "Rohan is vegetarian"}]}
    assert (await box.run(ToolCall("c2", "forget_memory", {"memory_id": "s1"}))).result == {"forgotten": "s1"}
    assert (await box.run(ToolCall("c3", "forget_memory", {"everything": True}))).result == {"forgotten": "everything"}
    assert fake.deleted == ["s1", "all:u"]


async def test_an_observed_fact_is_stored_as_is_and_still_screened():
    fake = FakeMem0()
    await Mem0Memory(fake).note("u", "Stopped at Suraj Dhaba on the way to Delhi")
    await Mem0Memory(fake).note("u", "Stopped at SBI bank account branch")      # never kept: money
    assert fake.added == [([{"role": "user", "content": "Stopped at Suraj Dhaba on the way to Delhi"}], "u")]


FORGET_ALL = ["sab bhul jao", "Sam sab bhool jao", "सब भूल जाओ", "sab kuch bhool jao", "सब कुछ भूल जाइए",
              "mere baare mein sab bhool jao", "jo bhi yaad hai sab bhul jaao", "Sam, forget everything",
              "meri memory delete kar do", "saari memory clear karo", "मेरी memory delete करो"]
NOT_FORGET_ALL = ["cheesecake wali baat bhool jao", "main sab bhool gaya", "kya tum sab bhool gayi?",
                  "sab yaad rakhna", "kuch mat bhoolna", "chalo sab bhool jaate hain aur chai peete hain",
                  "phone ki memory full hai", "sab bhool jao mat"]


@pytest.mark.parametrize("text", FORGET_ALL)
def test_asking_to_forget_everything_is_a_fixed_phrase(text):
    assert forgets_everything(text)


@pytest.mark.parametrize("text", NOT_FORGET_ALL)
def test_one_fact_or_talk_about_forgetting_is_not_a_wipe(text):
    assert not forgets_everything(text)


# ---- topics: what a memory is about, tagged when it is saved ----------------------------

from sam.adapters.base import LlmEvent
from sam.adapters.fake import FakeLlm
from sam.memory import Fact


class Store:
    def __init__(self):
        self.payloads = {}

    def update(self, vector_id, vector=None, payload=None):
        self.payloads.setdefault(vector_id, {}).update(payload)


async def test_a_saved_fact_is_tagged_with_its_topics():
    fake = ExtractingMem0(["Travels with their dog Bruno"])
    fake.vector_store = Store()
    tagger = FakeLlm([[LlmEvent(text="<think>a pet</think>stay, other")]])
    await Mem0Memory(fake, tagger=tagger).remember("u", "Bruno hamesha saath aata hai")
    assert fake.vector_store.payloads == {"m0": {"topics": ["other", "stay"]}}
    assert "Travels with their dog Bruno" in tagger.received[0][0]["content"]


async def test_recall_carries_topics_and_tags_old_facts_later():
    class Tagged(FakeMem0):
        async def search(self, query, **kw):
            return {"results": [{"id": "a", "memory": "Is vegetarian", "metadata": {"topics": ["food"]}},
                                {"id": "b", "memory": "Likes lakes"}]}
    fake = Tagged()
    fake.vector_store = Store()
    memory = Mem0Memory(fake, tagger=FakeLlm([[LlmEvent(text="sights")]]))
    found = await memory.recall("u", "kuch khaana")
    assert found == ["Is vegetarian", "Likes lakes"]
    assert isinstance(found[0], Fact) and found[0].topics == {"food"} and found[1].topics == frozenset()
    await asyncio.gather(*memory._tagging.values())
    assert fake.vector_store.payloads == {"b": {"topics": ["sights"]}}


async def test_a_search_gets_every_fact_on_its_topic_not_just_the_similar_ones():
    class All(FakeMem0):
        async def get_all(self, *, filters=None, top_k=20, **kw):
            return {"results": [
                {"id": "a", "memory": "Is vegetarian", "metadata": {"topics": ["food"]}, "created_at": "2026-10-01"},
                {"id": "b", "memory": "Likes lakes", "metadata": {"topics": ["sights"]}, "created_at": "2026-10-02"},
                {"id": "c", "memory": "Loves Haldiram's", "metadata": {"topics": ["food"]}, "created_at": "2026-10-03"},
                {"id": "d", "memory": "Card number ends in 1111", "metadata": {"topics": ["food"]}}]}
    assert await Mem0Memory(All()).about("u", {"food"}) == ["Loves Haldiram's", "Is vegetarian"]
