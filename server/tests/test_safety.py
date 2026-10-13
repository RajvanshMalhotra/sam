import pytest

from sam.safety import is_drowsy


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
