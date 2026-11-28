# More features

Features discussed during the demo build (Nov 2026) that Sam doesn't do yet. The first four are shown in the
"Sam — Product Film", so they come first.

## Shown in the film, build first

1. **Hotel price comparison.** "Travelling? Compares hotel prices and Airbnbs, hands-free. Just tell Sam."
   Real per-night prices for hotels near the destination or the night's stop, not just Google's ₹–₹₹₹₹ price level
   (`google_places.py` already fetches `priceLevel` and `userRatingCount`). Sam reads out the top two or three, and
   the full comparison goes to the driver's Telegram, not email.
2. **Airbnb / homestay comparison**, side by side with the hotels in the same answer and the same Telegram message.
3. **Favourites from visits.** After a stop at a place (a fort, a café, a restaurant, or the destination), Sam asks
   "Favourites mein add kar doon?". Then "mere favourite cafe le chalo" navigates there, and "favourites mein kya hai"
   lists them. It builds on `visits.py` / `place_near`.
4. **Real now-playing on the car's music card.** The card says "Nothing playing" even when a song is playing; it
   should show the title and artist. On a phone this needs the music app's media session (notification access,
   `NowPlayingListener`).

## Music

5. **Play without ever leaving Sam.** A song request must start the music app silently in the background. Today
   `MusicPlayer` opens the app and jumps back to Sam (with an 800 ms backstop), which can still flash the other app.
   Control playback through the media session and never bring the music app to the front.

## Orders and messages

6. **Blinkit and Zepto ordering.** Only Instamart orders by voice today (Swiggy MCP, read back, ordered after a
   spoken yes, cash on delivery). Blinkit and Zepto get a shopping list with one-tap links only.
7. **First real Instamart order.** It passes 15/15 against a stand-in Instamart but hasn't been tried on the real
   Swiggy account. Never place a real order without the user's explicit yes.
8. **Hands-free WhatsApp** through Twilio once the Trust Hub/KYC profile is approved (sandbox +1 415 523 8886 is
   ready). Until then, sends fall back to tap-to-send.
9. **Hands-free email.** `send_email` is tap-to-send today; it could send directly after a spoken confirmation.

## Voice

10. **Questions that sound like questions.** Gnani's TTS takes only the text, voice and speed, so Sam's questions
    come out flat. Look for a voice or setting with rising intonation, or a TTS with pitch/SSML control for
    questions.

## Bigger ideas

11. **Trip moments.** Laughter detection on the phone over a ~20 s ring buffer saves the joke and the laugh as a
    "moment". "Aaj ke top 3 moments" replays them, and they can make a shareable trip reel. It's opt-in with every
    passenger's consent and stays on the device. Design: `docs/specs/2026-10-13-private-observant-sam-design.md`, §8.
12. **Aftermarket head units.** Run Sam as a mini screen on aftermarket in-car displays, not just a phone in a mount.
    That's the positioning behind the launch ad: more personal, cleaner, adapts to the driver.
