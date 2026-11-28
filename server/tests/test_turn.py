import asyncio

from sam.adapters.base import LlmEvent, ToolCall
from sam.adapters.fake import FakeLlm
from sam.modes import Mode
from sam.protocol import Navigate, NavPoint, Priority
from sam.speech import TurnTimer
from sam.tools import ToolBox, ToolOutcome
from sam.turn import FILLERS, TurnRunner, trim_history

NAV = Navigate(destination=NavPoint(lat=15.36, lng=75.12, label="Hubli"), waypoints=[])


class RecordingSink:
    def __init__(self):
        self.spoken, self.navs, self.modes = [], [], []

    async def speak(self, text, priority):
        assert priority is Priority.ANSWER
        self.spoken.append(text)

    async def navigate(self, action):
        self.navs.append(action)

    async def mode_changed(self, mode):
        self.modes.append(mode)


class StubToolBox:
    def __init__(self, outcomes):
        self.outcomes, self.calls = outcomes, []

    async def run(self, call):
        self.calls.append(call.name)
        return self.outcomes[call.name]


def runner(llm, toolbox=None, rounds=3):
    return TurnRunner(llm, toolbox or StubToolBox({}), TurnTimer(), max_tool_rounds=rounds)


async def test_plain_answer_is_spoken_sentence_by_sentence():
    llm = FakeLlm([[LlmEvent(text="Haan, petrol pump "), LlmEvent(text="mil jayega. Left side mein.")]])
    sink = RecordingSink()
    new = await runner(llm).run("SYS", [], "petrol pump?", sink)
    assert sink.spoken == ["Haan, petrol pump mil jayega.", "Left side mein."]
    assert [m["role"] for m in new] == ["user", "assistant"]
    assert llm.received[0][0] == {"role": "system", "content": "SYS"}


async def test_tool_round_speaks_filler_runs_tool_and_answers():
    llm = FakeLlm([
        [LlmEvent(tool_calls=[ToolCall("c1", "find_places_ahead", {"category": "fuel"})])],
        [LlmEvent(text="HP pump 6 km par hai.")],
    ])
    tools = StubToolBox({"find_places_ahead": ToolOutcome({"places": [{"name": "HP", "km_ahead": 6}]})})
    sink = RecordingSink()
    new = await runner(llm, tools).run("SYS", [], "petrol?", sink)
    assert sink.spoken == ["HP pump 6 km par hai."]          # a quick lookup needs no filler
    assert [m["role"] for m in new] == ["user", "assistant", "tool", "assistant"]
    assert new[1]["tool_calls"][0]["function"]["name"] == "find_places_ahead"
    assert new[2] == {"role": "tool", "tool_call_id": "c1", "content": '{"places": [{"name": "HP", "km_ahead": 6}]}'}
    assert llm.received[1][-1]["role"] == "tool"


async def test_navigate_and_mode_changes_reach_the_sink():
    llm = FakeLlm([
        [LlmEvent(text="Chalo. "), LlmEvent(tool_calls=[ToolCall("a", "start_navigation", {"destination": "Hubli"}),
                                                        ToolCall("b", "set_mode", {"mode": "trip"})])],
        [LlmEvent(text="Hubli 6 ghante.")],
    ])
    tools = StubToolBox({"start_navigation": ToolOutcome({"ok": 1}, navigate=NAV),
                         "set_mode": ToolOutcome({"mode": "trip"}, mode=Mode.TRIP)})
    sink = RecordingSink()
    await runner(llm, tools).run("SYS", [], "Hubli chalo, trip mode", sink)
    assert sink.navs == [NAV] and sink.modes == [Mode.TRIP]
    assert not set(FILLERS) & set(sink.spoken)  # model already said something
    assert sorted(tools.calls) == ["set_mode", "start_navigation"]


async def test_malformed_tool_json_continues_with_error_result():
    llm = FakeLlm([
        [LlmEvent(tool_calls=[ToolCall("c1", "trip_status", {"_invalid_json": "{oops"})])],
        [LlmEvent(text="Maaf kijiye, phir se boliye.")],
    ])
    sink = RecordingSink()
    new = await runner(llm, ToolBox(navigator=None)).run("SYS", [], "kitna door?", sink)
    assert '"invalid_arguments"' in new[2]["content"]
    assert sink.spoken[-1] == "Maaf kijiye, phir se boliye."


async def test_out_of_lookups_answers_from_what_it_found_instead_of_giving_up():
    looping = [[LlmEvent(tool_calls=[ToolCall(f"c{i}", "trip_status", {})])] for i in range(2)]
    llm = FakeLlm(looping + [[LlmEvent(text="Bas 5 km bacha hai.")]])
    tools = StubToolBox({"trip_status": ToolOutcome({"remaining_km": 5})})
    sink = RecordingSink()
    new = await runner(llm, tools, rounds=2).run("SYS", [], "?", sink)
    assert sink.spoken[-1] == "Bas 5 km bacha hai."
    assert llm.tools_seen[-1] == []          # the last round may only answer
    assert "tool_calls" not in new[-1]
    assert len(tools.calls) == 1             # the same lookup again in one turn gets the first answer (2026-11-10)


async def test_timer_marks_llm_and_sentence_stages():
    timer = TurnTimer()
    timer.start()
    await TurnRunner(FakeLlm([[LlmEvent(text="Theek hai, chalte hain.")]]), StubToolBox({}), timer).run(
        "SYS", [], "chalo", RecordingSink())
    assert {"llm_first_text", "first_sentence"} <= set(timer.marks)


def test_trim_history_starts_at_a_user_message():
    history = [
        {"role": "user", "content": "1"}, {"role": "assistant", "content": "", "tool_calls": []},
        {"role": "tool", "tool_call_id": "x", "content": "{}"}, {"role": "assistant", "content": "a"},
        {"role": "user", "content": "2"}, {"role": "assistant", "content": "b"},
    ]
    assert trim_history(history, max_messages=4) == history[4:]
    assert trim_history(history, max_messages=10) == history


class SlowLlm:
    """First output arrives after `delay` seconds; later rounds answer instantly."""
    def __init__(self, delay, first):
        self.delay, self.first, self.rounds = delay, first, 0

    async def stream(self, messages, tools, tool_choice=None):
        self.rounds += 1
        if self.rounds == 1:
            await asyncio.sleep(self.delay)
            yield self.first
        else:
            yield LlmEvent(text="HP pump 6 km par hai.")


async def test_slow_first_token_speaks_filler_while_waiting():
    llm = SlowLlm(0.2, LlmEvent(text="Petrol pump paas mein hai."))
    sink = RecordingSink()
    await TurnRunner(llm, StubToolBox({}), TurnTimer(), first_output_deadline_s=0.05).run("SYS", [], "petrol?", sink)
    assert sink.spoken[0] in FILLERS and sink.spoken[1:] == ["Petrol pump paas mein hai."]


async def test_filler_is_not_repeated_when_slow_reply_is_a_slow_tool():
    llm = SlowLlm(0.2, LlmEvent(tool_calls=[ToolCall("c1", "find_places_ahead", {"category": "fuel"})]))
    tools = StubToolBox({"find_places_ahead": ToolOutcome({"places": [{"name": "HP", "km_ahead": 6}]})})
    sink = RecordingSink()
    await TurnRunner(llm, tools, TurnTimer(), first_output_deadline_s=0.05).run("SYS", [], "petrol?", sink)
    assert sink.spoken[0] in FILLERS and sink.spoken[1:] == ["HP pump 6 km par hai."]


async def test_a_runaway_reply_is_cut_at_the_cap_and_history_keeps_only_what_was_said():
    llm = FakeLlm([[LlmEvent(text="Ek 0.3 km. Do 1.3 km. Teen 2 km. Char 3 km. Paanch 4 km. Chhe 5 km. Saat 6 km.")]])
    sink = RecordingSink()
    new = await runner(llm).run("SYS", [], "top five?", sink, context="Trip: Going to Delhi, 120 km and about 150 minutes left.")
    assert sink.spoken == ["Ek 0.3 km.", "Do 1.3 km.", "Teen 2 km.", "Char 3 km.", "Paanch 4 km."]
    assert new[-1]["content"] == "Ek 0.3 km. Do 1.3 km. Teen 2 km. Char 3 km. Paanch 4 km."


async def test_preamble_before_a_tool_call_is_capped_too():
    llm = FakeLlm([
        [LlmEvent(text="Dekhta hoon. Aage ke dhabe check karta hoon. Ek minute. Bas ek second. Ruko zara. Haan."),
         LlmEvent(tool_calls=[ToolCall("c1", "find_places_ahead", {"category": "food"})])],
        [LlmEvent(text="Dhaba 0.3 km aage hai.")],
    ])
    tools = StubToolBox({"find_places_ahead": ToolOutcome({"places": [{"name": "Dhaba", "km_ahead": 0.3}]})})
    sink = RecordingSink()
    new = await runner(llm, tools).run("SYS", [], "khana?", sink)
    assert sink.spoken[:5] == ["Dekhta hoon.", "Aage ke dhabe check karta hoon.", "Ek minute.", "Bas ek second.",
                               "Ruko zara."] and sink.spoken[-1] == "Dhaba 0.3 km aage hai."
    assert new[1]["tool_calls"][0]["function"]["name"] == "find_places_ahead"


async def test_sentences_are_respelled_before_they_are_spoken():
    class UpperSpeller:
        async def respell(self, s): return s.upper()
    sink = RecordingSink()
    llm = FakeLlm([[LlmEvent(text="aage hai.")]])
    new = await TurnRunner(llm, StubToolBox({}), TurnTimer(), speller=UpperSpeller()).run("SYS", [], "?", sink)
    assert sink.spoken == ["AAGE HAI."] and new[-1]["content"] == "AAGE HAI."


async def test_a_catalog_line_sam_says_himself_is_spoken_in_character_and_never_twice():
    from sam.tools import ToolBox
    class QuoteSink(RecordingSink):
        def __init__(self):
            super().__init__(); self.quotes = []
        async def quote(self, ref): self.quotes.append(ref.id)
    llm = FakeLlm([[LlmEvent(tool_calls=[ToolCall("c1", "quote_line", {"id": "picture_baaki"})])],
                   [LlmEvent(text="Picture अभी बाकी है मेरे दोस्त! अरे ओ सांभा! 20 minute बचे हैं।")]])
    sink = QuoteSink()
    await TurnRunner(llm, ToolBox(navigator=None), TurnTimer()).run("SYS", [], "traffic khul gaya", sink)
    assert sink.quotes == ["picture_baaki", "arre_o_sambha"]
    assert sink.spoken == ["20 minute बचे हैं।"]


async def test_worked_examples_come_after_the_system_prompt_but_never_enter_history():
    from sam.persona import EXAMPLES
    llm = FakeLlm([[LlmEvent(text="ठीक है।")]])
    new = await runner(llm).run("SYS", [{"role": "user", "content": "pehle"}, {"role": "assistant", "content": "हाँ।"}],
                                "ab?", RecordingSink())
    sent = llm.received[0]
    assert sent[0] == {"role": "system", "content": "SYS"}
    assert sent[1:1 + len(EXAMPLES)] == EXAMPLES
    assert sent[1 + len(EXAMPLES)]["content"] == "pehle"
    assert all(m not in new for m in EXAMPLES)


async def test_a_sentence_naming_an_example_place_is_never_spoken():
    sink = RecordingSink()
    llm = FakeLlm([[LlmEvent(text="अरे वाह, Sher-e-Example Dhaba तो सही निकला। चलो, आगे बढ़ते हैं।")]])
    new = await runner(llm).run("SYS", [], "Ye dhaba toh mast nikla!", sink)
    assert sink.spoken == ["चलो, आगे बढ़ते हैं।"]
    assert "Example" not in new[-1]["content"]


def test_quote_matching_keeps_hindi_vowel_signs():
    from sam.turn import _norm
    assert _norm("कितने आदमी थे?") != _norm("कितना आदमी था?")
    assert _norm("Picture अभी बाकी है मेरे दोस्त!") == _norm("picture अभी बाकी है, मेरे दोस्त")



class SlowToolBox(StubToolBox):
    def __init__(self, outcomes, delay):
        super().__init__(outcomes)
        self.delay = delay

    async def run(self, call):
        await asyncio.sleep(self.delay)
        return await super().run(call)


def _lookup_turn():
    return FakeLlm([[LlmEvent(tool_calls=[ToolCall("c1", "find_places_ahead", {"category": "fuel"})])],
                    [LlmEvent(text="HP pump 6 km par hai.")]])


async def test_a_slow_lookup_gets_one_short_filler_while_waiting():
    tools = SlowToolBox({"find_places_ahead": ToolOutcome({"places": [{"name": "HP", "km_ahead": 6}]})}, delay=0.2)
    sink = RecordingSink()
    await TurnRunner(_lookup_turn(), tools, TurnTimer(), filler_after_s=0.05).run("SYS", [], "petrol?", sink)
    assert sink.spoken[0] in FILLERS and sink.spoken[1:] == ["HP pump 6 km par hai."]


async def test_fillers_vary_from_turn_to_turn():
    runner_ = TurnRunner(FakeLlm([]), SlowToolBox({"find_places_ahead": ToolOutcome({"places": [{"name": "HP", "km_ahead": 6}]})}, delay=0.1),
                         TurnTimer(), filler_after_s=0.02)
    heard = []
    for _ in range(4):
        runner_._llm = _lookup_turn()
        sink = RecordingSink()
        await runner_.run("SYS", [], "petrol?", sink)
        heard.append(sink.spoken[0])
    assert all(a != b for a, b in zip(heard, heard[1:]))


async def test_changing_context_goes_after_the_fixed_prompt_and_examples():
    from sam.persona import EXAMPLES
    llm = FakeLlm([[LlmEvent(text="ठीक है।")]])
    await runner(llm).run("SYS", [], "ab?", RecordingSink(), context="Now: 21:30.")
    sent = llm.received[0]
    assert sent[0]["content"] == "SYS"
    assert sent[1 + len(EXAMPLES)] == {"role": "system", "content": "Now: 21:30."}


async def test_a_distance_or_open_claim_with_nothing_from_maps_is_not_spoken():
    # Maps was down; web search found "Krishna Cafe 4.1 of 5 bubbles" and Evon said "3 km आगे है, खुला है" (2026-10-14)
    from sam.turn import NOT_FROM_MAPS
    llm = FakeLlm([
        [LlmEvent(tool_calls=[ToolCall("c1", "web_search", {"query": "restaurants near Thanesar"})])],
        [LlmEvent(text="Krishna Cafe 3 km आगे है, खुला है। लोग इसे पसंद करते हैं। Mezbaan भी अच्छा है।")],
    ])
    tools = StubToolBox({"web_search": ToolOutcome({"results": [{"title": "Krishna Cafe", "snippet": "4.1 of 5"}]})})
    sink = RecordingSink()
    new = await runner(llm, tools).run("SYS", [], "aaspaas kaunse restaurant khule hain", sink)
    assert sink.spoken == [NOT_FROM_MAPS, "लोग इसे पसंद करते हैं।", "Mezbaan भी अच्छा है।"]
    assert "3 km" not in new[-1]["content"]


async def test_distances_from_maps_are_spoken():
    llm = FakeLlm([
        [LlmEvent(tool_calls=[ToolCall("c1", "find_places_ahead", {"category": "food"})])],
        [LlmEvent(text="Kanha Dhaba 4 km आगे है, खुला है।")],
    ])
    tools = StubToolBox({"find_places_ahead": ToolOutcome(
        {"places": [{"name": "Kanha Dhaba", "km_ahead": 4.0, "open_now": True}]})})
    sink = RecordingSink()
    await runner(llm, tools).run("SYS", [], "dhaba?", sink)
    assert sink.spoken == ["Kanha Dhaba 4 km आगे है, खुला है।"]


async def test_an_active_route_in_the_context_counts_as_from_maps():
    llm = FakeLlm([[LlmEvent(text="Delhi अभी 120 km दूर है।")]])
    sink = RecordingSink()
    await runner(llm).run("SYS", [], "kitna door?", sink, context="Trip: Going to Delhi, 120 km and about 150 minutes left.")
    assert sink.spoken == ["Delhi अभी 120 km दूर है।"]


async def test_sam_never_says_his_last_answer_again_word_for_word():
    # asked again for *other* places, Evon repeated "Brahma Sarovar is a beautiful sunset spot." (2026-10-14)
    history = [{"role": "user", "content": "aisi jagah batao"},
               {"role": "assistant", "content": "Brahma Sarovar is a beautiful sunset spot. People love the golden hour there."}]
    llm = FakeLlm([[LlmEvent(text="Brahma Sarovar is a beautiful sunset spot. People love the golden hour there.")],
                   [LlmEvent(text="इसके अलावा Jyotisar अच्छा है।")]])
    sink = RecordingSink()
    await runner(llm).run("SYS", history, "maine poocha aur koi jagah", sink)
    assert sink.spoken == ["इसके अलावा Jyotisar अच्छा है।"]
    assert any("last answer" in m["content"] for m in llm.received[1] if m["role"] == "system")


async def test_an_english_reply_to_hinglish_is_said_in_hinglish():
    class Speller:
        async def respell(self, s):
            return s

        async def to_hinglish(self, s):
            return "Jyotisar एक अच्छी जगह है।"

    llm = FakeLlm([[LlmEvent(text="Jyotisar is a lovely place.")]])
    sink = RecordingSink()
    await TurnRunner(llm, StubToolBox({}), TurnTimer(), speller=Speller()).run("SYS", [], "koi aur jagah batao yaar", sink)
    assert sink.spoken == ["Jyotisar एक अच्छी जगह है।"]
    sink = RecordingSink()
    llm = FakeLlm([[LlmEvent(text="Jyotisar is a lovely place.")]])
    await TurnRunner(llm, StubToolBox({}), TurnTimer(), speller=Speller()).run("SYS", [], "any other nice place?", sink)
    assert sink.spoken == ["Jyotisar is a lovely place."]           # they spoke English: English is right


async def test_a_reminder_is_confirmed_in_the_words_of_its_result():
    # the reminder was set for 10 minutes ("dus minute pehle") but Evon said "2 minutes", its own guess (2026-10-14)
    llm = FakeLlm([[LlmEvent(tool_calls=[ToolCall("c1", "remind_before_stop", {"place": "Mannat dhaba", "minutes_before": 2})])]])
    tools = StubToolBox({"remind_before_stop": ToolOutcome({"will_remind": "Mannat Haveli", "minutes_before": 10},
                                                           say="Mannat Haveli से 10 minute पहले बता दूँगी।")})
    sink = RecordingSink()
    new = await runner(llm, tools).run("SYS", [], "mannat dhaba se dus minute pehle bata dena", sink)
    assert sink.spoken == ["Mannat Haveli से 10 minute पहले बता दूँगी।"] and len(llm.received) == 1
    assert new[-1] == {"role": "assistant", "content": "Mannat Haveli से 10 minute पहले बता दूँगी।"}


async def test_a_reminder_promise_without_a_reminder_set_is_not_made():
    # "ठीक है, Manna dhaba आने से 2 minute पहले बताऊँगा।" with no reminder set at all (2026-10-14)
    from sam.turn import NOT_REMINDED
    llm = FakeLlm([[LlmEvent(text="ठीक है, Manna dhaba आने से 2 minute पहले बताऊँगा।")]])
    sink = RecordingSink()
    await runner(llm).run("SYS", [], "mannat aaye toh bata dena", sink)
    assert sink.spoken == [NOT_REMINDED]


async def test_sam_speaks_of_herself_as_a_woman():
    llm = FakeLlm([[LlmEvent(text="मैं देखता हूँ, बता दूँगा। ठीक है, बताऊँगा।")]])
    sink = RecordingSink()
    await runner(llm).run("SYS", [], "dekho", sink)
    assert sink.spoken == ["मैं देखती हूँ, बता दूँगी।", "ठीक है, बताऊँगी।"]
    from sam.turn import feminine
    assert feminine("मैं कर सकता हूँ और वह जाता है।") == "मैं कर सकती हूँ और वह जाता है।"   # only her own forms


async def test_a_hinglish_rewrite_still_written_in_latin_letters_gets_respelled():
    from sam.speller import Speller

    class Llm:
        def __init__(self):
            self.prompts = []

        async def stream(self, messages, tools, tool_choice=None):
            self.prompts.append(messages[0]["content"][:20])
            if "Translate the user" in messages[0]["content"]:
                yield LlmEvent(text="Nahi thrilling jagah aage, lekin RK Dhaba 4 km door hai.")
            else:
                yield LlmEvent(text="नहीं thrilling जगह आगे, लेकिन RK Dhaba 4 km दूर है।")

    llm = Llm()
    out = await Speller(llm).to_hinglish("No thrilling places ahead, but RK Dhaba 4 km away.")
    assert out == "नहीं thrilling जगह आगे, लेकिन RK Dhaba 4 km दूर है।" and len(llm.prompts) == 2


async def test_tool_call_markup_in_the_reply_is_never_spoken():
    # Evon wrote "<tool_call>" as text in its answer and the page showed it (2026-10-14)
    llm = FakeLlm([[LlmEvent(text="<tool_call>\n"), LlmEvent(text='{"name": "web_search", "arguments": {}}\n'),
                    LlmEvent(text="</tool_call>\nKunti Ghat 2.5 km दूर है।")]])
    sink = RecordingSink()
    await TurnRunner(llm, StubToolBox({}), TurnTimer()).run("SYS", [], "jagah", sink,
                                                            context="Trip: Going to Delhi, 120 km and about 150 minutes left.")
    assert sink.spoken == ["Kunti Ghat 2.5 km दूर है।"]


async def test_a_sentence_borrowed_from_the_examples_is_never_said_and_is_looked_up_instead():
    # "petrol pump kahan hai" got the prompt's own style line as an answer, with no search (2026-10-16)
    llm = FakeLlm([[LlmEvent(text="Example pump 0.4 km आगे है, एक minute में।")],
                   [LlmEvent(tool_calls=[ToolCall("c1", "trip_status", {})])],
                   [LlmEvent(text="बस 40 minute और।")]])
    sink = RecordingSink()
    tools = StubToolBox({"trip_status": ToolOutcome({"remaining_km": 52, "eta_minutes": 40})})
    await runner(llm, tools).run("SYS", [], "petrol pump kahan hai", sink)
    assert sink.spoken == ["बस 40 minute और।"]
    assert "from the examples" in llm.received[1][-1]["content"]


class ThinkingLlm(FakeLlm):
    """Thinks before it answers: its first event comes only after a pause."""
    def __init__(self, replies, pause=0.05):
        super().__init__(replies)
        self.pause = pause

    async def stream(self, messages, tools, tool_choice=None):
        await asyncio.sleep(self.pause)
        async for event in super().stream(messages, tools, tool_choice):
            yield event


class HarmlessToolBox(StubToolBox):
    def harmless(self, call):
        return call.name in ("search", "web_search")


def early_runner(llm, early, toolbox):
    return TurnRunner(llm, toolbox, TurnTimer(), early=early)


async def test_lookups_start_while_evon_thinks_and_are_not_run_twice():
    search = ToolCall("t1", "search", {"what": "cafe", "near": "Delhi"})
    llm = ThinkingLlm([[LlmEvent(tool_calls=[search])], [LlmEvent(text="Cafe Sandoz 0.3 km.")]])
    early = FakeLlm([[LlmEvent(tool_calls=[ToolCall("e1", "search", {"near": "delhi ", "what": "Cafe"})])]])
    tools = HarmlessToolBox({"search": ToolOutcome({"places": [{"name": "Cafe Sandoz", "km_away": 0.3}]})})
    sink = RecordingSink()
    new = await early_runner(llm, early, tools).run("SYS", [], "best cafes in delhi", sink)
    assert tools.calls == ["search"]                       # started early, used once
    assert new[2]["tool_call_id"] == "t1" and sink.spoken == ["Cafe Sandoz 0.3 km."]


async def test_a_lookup_evon_did_not_ask_for_is_never_used():
    llm = ThinkingLlm([[LlmEvent(tool_calls=[ToolCall("t1", "web_search", {"query": "Nidhivan hotel price"})])],
                   [LlmEvent(text="₹3,950 on Booking.com.")]])
    early = FakeLlm([[LlmEvent(tool_calls=[ToolCall("e1", "search", {"what": "hotel"})])]])
    tools = HarmlessToolBox({"search": ToolOutcome({"places": []}),
                             "web_search": ToolOutcome({"results": [{"snippet": "₹3,950"}]})})
    new = await early_runner(llm, early, tools).run("SYS", [], "price compare karo", RecordingSink())
    assert [m["tool_call_id"] for m in new if m["role"] == "tool"] == ["t1"]
    assert "₹3,950" in new[2]["content"]


async def test_lookups_that_change_something_wait_for_evon():
    llm = ThinkingLlm([[LlmEvent(tool_calls=[ToolCall("t1", "start_navigation", {"destination": "Hubli"})])],
                   [LlmEvent(text="Chalo.")]])
    early = FakeLlm([[LlmEvent(tool_calls=[ToolCall("e1", "start_navigation", {"destination": "Hubli"})])]])
    tools = HarmlessToolBox({"start_navigation": ToolOutcome({"ok": 1})})
    await early_runner(llm, early, tools).run("SYS", [], "hubli chalo", RecordingSink())
    assert tools.calls == ["start_navigation"]                   # once, and only when Evon asked


def test_a_web_search_in_other_words_order_is_the_same_lookup():
    from sam.turn import _same_lookup
    a = ToolCall("a", "web_search", {"query": "nidhivan sarovar portico price vrindavan"})
    b = ToolCall("b", "web_search", {"query": "Nidhivan Sarovar Portico Vrindavan price"})
    assert _same_lookup(a) == _same_lookup(b)
