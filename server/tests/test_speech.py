from sam.speech import SentenceSplitter, TurnTimer


def test_emits_sentence_once_followed_by_space():
    s = SentenceSplitter()
    assert s.feed("Petrol pump 6 km par") == []
    assert s.feed(" hai. Left") == ["Petrol pump 6 km par hai."]
    assert s.flush() == "Left"
    assert s.flush() is None


def test_does_not_split_decimals():
    s = SentenceSplitter()
    assert s.feed("Bas 6.5 km aur. ") == ["Bas 6.5 km aur."]


def test_splits_on_devanagari_danda():
    s = SentenceSplitter()
    assert s.feed("पेट्रोल पंप 6 km पर है। बाईं ओर") == ["पेट्रोल पंप 6 km पर है।"]


def test_merges_short_fragments_into_next_sentence():
    s = SentenceSplitter()
    assert s.feed("Haan. Petrol pump 6 km. Aage") == ["Haan. Petrol pump 6 km."]


def test_timer_records_first_mark_in_ms():
    ticks = iter([10.0, 10.25, 10.5, 10.9])
    t = TurnTimer(clock=lambda: next(ticks))
    t.start()
    t.mark("stt_final")
    t.mark("first_audio")
    t.mark("first_audio")
    assert t.marks == {"stt_final": 250, "first_audio": 500}
