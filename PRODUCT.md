# Product

<!-- impeccable:product-schema 1 -->

## Platform

android

## Users
Drivers in India, with equal weight on two moments: the daily city commute (traffic, music, calls, the same roads) and
the road trip with family or friends (highways, dhaba stops, a plan for the day). The phone sits on a dashboard mount
in a car with no screen, or the same app runs on an aftermarket Android stereo (1024×600). The driver's hands and eyes
belong to the road; they talk to Sam and glance at the screen.

The first audience to win is Gnani.ai's hackathon judges, in a live demo and a short video this week. Gnani is a voice
AI company; the judges want voice to be the highlight.

## Product Purpose
Sam is a Hinglish voice co-passenger: "Hey Sam" and he finds places along the route, starts navigation in Google Maps,
plans trips, plays music, calls people, writes WhatsApp messages, keeps watch for stops and handles SOS. Success is a
driver who keeps Sam running on every drive, and a demo where people remember one line.

## Positioning
"Give your car a voice. Any voice." Sam can speak in the cloned voice of someone the driver loves (Papa, Mummy, a
friend), recorded live by that person reading a consent line. Spoken comparison on stage: "Iron Man had JARVIS. Your
car has Sam." (JARVIS, FRIDAY and Alexa are others' trademarks: never in the app's name, logo or store page.)

## Operating Context
- Glanced at while driving, in Indian daylight glare and at night; arm's length on a mount.
- Voice first: wake word "Hey Sam" on the phone; the screen confirms what was heard and what was done.
- Speech: Gnani Prisma (hears), Evon (thinks, self-hosted), Gnani Timbre and voice cloning (speaks).
- Google Maps does the turn-by-turn; Sam's screen sits behind or beside it.
- Right-hand-drive cars: the driver sits on the right.

## Capabilities and Constraints
- Native Android (Kotlin, views built in code), minSdk 29; the same APK has the phone screen, the stereo screen
  (same activity, landscape) and an Android Auto service (templates only).
- Live state the screen can show: Sam's status (waiting, listening, thinking, speaking), whose voice he speaks in,
  what the driver said, Sam's whole answer, what he did (route opened, call started), places found (name, km, rating,
  open now), the "suit up" briefing (destination, km, time, weather there, one stop), now playing, mode
  (Simple/Trip/Date), connection, GPS speed and position.
- Requested by the user: a background showing the car driving on the road, day by day and night by night; Sam in the
  middle; a configurable bar of favourite apps on one side (defaults: Phone, the music app, Maps); pop-up cards with
  real animation; mute and SOS always reachable; very low distraction.
- Undecided: whether the app bar sits left or right by default.

## Brand Commitments
- Name: Sam. Voice: a warm Hinglish friend; Hindi in Devanagari, English in Latin letters.
- Earlier visual attempts (teal-on-dark card kit; Indian road-signage stones; a flat illustrated road with a car from
  behind and a glass bubble with eyes) were rejected as not good enough.

## Evidence on Hand
- Real lines from live runs: "Mysuru 148 km दूर है, लगभग ढाई घंटे", "रास्ते में Sadda Punjabi Dhaba 10.7 km आगे है,
  rating 4.5", weather "23°C, cloudy, 91% rain".
- No users, testimonials, ratings or usage numbers exist yet: never invent them.

## Product Principles
1. The road comes first: nothing on screen competes with driving; motion only where it means something.
2. Voice is the hero: the screen answers to Sam's voice and makes it visible.
3. Say what happened, never more: "route opened", "ready to send", never "sent" or "booked" unless it was.
4. One thing at a time: one status, one answer, one card.
5. Personal: it's your car, your people's voices, your apps.

## Accessibility & Inclusion
Readable at arm's length in glare and at night (contrast at least 4.5:1, large type); status never by colour alone;
respects reduced motion; every control at least 48 dp; Devanagari and Latin both render well.
