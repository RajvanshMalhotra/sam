import pytest

from sam.safety import is_drowsy, is_sos


@pytest.mark.parametrize("text", [
    "yes ma'am mujhe neend aa rahi hai", "bahut nind aa rahi hai yaar", "I'm feeling sleepy",
    "aankhen band ho rahi hain", "main bahut thak gaya hoon", "jhapki aa rahi hai", "I'm so drowsy",
    "मुझे नींद आ रही है",
])
def test_drowsy_driver_is_recognised(text):
    assert is_drowsy(text)


@pytest.mark.parametrize("text", ["agla petrol pump?", "neend ke liye koi hotel batao kal ke liye", "Mysuru chalo"])
def test_ordinary_requests_are_not(text):
    assert not is_drowsy(text)


@pytest.mark.parametrize("text", [
    "SOS", "sos sos", "S.O.S.", "emergency hai", "it's an emergency", "Emergency! jaldi",
    "accident ho gaya", "humara accident ho gaya hai", "we had an accident", "we crashed",
    "madad bhejo", "help bhejo jaldi", "send help", "ambulance bulao", "mujhe bachao", "bachao bachao",
    "एसओएस", "इमरजेंसी है", "एक्सीडेंट हो गया", "मदद भेजो", "बचाओ",
])
def test_a_call_for_help_is_recognised(text):
    assert is_sos(text)


@pytest.mark.parametrize("text", [
    "emergency exit kahan hai?", "emergency number kya hai India mein?", "emergency lane mein mat chalo",
    "emergency contact kaise add karun", "nearest emergency hospital kitna door hai",
    "in case of emergency kya karna chahiye", "emergency mein kya karein", "koi emergency nahi hai, bas chai",
    "SOS mat bhejo", "not an emergency",
    "aage accident ho gaya hai, traffic hai", "news mein accident hua hai",
    "paise bachao yaar", "toll bachao", "route plan karne mein help karo", "help me find a dhaba",
    "so sad", "also sure", "Mysuru chalo", "mujhe neend aa rahi hai",
])
def test_talk_about_emergencies_is_not(text):
    assert not is_sos(text)
