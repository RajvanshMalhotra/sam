# Give your car a voice. Any voice.

Status: built 2026-10-21 (user asked to build straight away to test the same day; this note replaces the plan doc).

## The pitch
- Brand line: **"Give your car a voice. Any voice."**
- Stage opener (spoken comparison only, never in the app's name, logo or store page): "Iron Man had JARVIS. Your car has Sam."
- Reel moment: Sam answers in Papa's voice: "बेटा, दो किलोमीटर आगे एक अच्छा ढाबा है…"
- Demo moment: "Hey Sam, suit up" → mission briefing in the chosen voice + briefing panel on the car screen.

Why: Gnani is a voice company; the hook shows its newest model (vachana-vc-v1 voice cloning) on top of Prisma and
Timbre, and explains itself in one line.

## Spike findings (2026-10-21, throwaway scripts)
- A cloned sentence arrives whole after 1.8–3.9 s (Timbre: first audio 0.3–1 s). The SSE endpoint doesn't stream it.
- Hinglish is fine; "2 km" is garbled and "दो किलोमीटर" is right, so numbers are written out before cloning.
- It speaks ~40% faster than Timbre; there's no speed setting. Not corrected yet; judge by ear on the phone.
- Clips can end on a stray sound. The trailing quiet is trimmed with a 40 ms fade.
- Gnani's firewall refuses uploads over ~400 KB, so recordings are 16 kHz and at most 12 s.

## What was built
- **Adding a voice** (setup screen, "Give Sam a voice"): name, relation, he/she, then 12 s recorded live while the owner
  reads the consent line ("Main apni awaaz Sam ko de raha hoon…"). `POST /voices`: Prisma must hear the consent words
  plus enough of the line (`consent_heard`), or nothing is kept (422 with what was heard). The embedding is stored per
  account in `var/voices/<user>/`; `DELETE /voices` removes it. Sam's fillers are cloned right away so they're instant.
- **Speaking in it**: `VoicedTts` wraps Timbre. With a voice chosen, each sentence is sent for cloning as soon as Sam
  writes it (`prepare`), so it's usually ready when the one before finishes. A failure, or 8 s without an answer, says
  that sentence in Sam's own voice. Famous lines keep their cast Timbre voice.
- **Persona**: while speaking as someone, the turn's context says whose voice it is, the Hindi verb forms to use, and
  how they address the driver (Papa/Mummy: "बेटा", friend: "यार"); Sam never claims to be them.
- **Switching**: "Papa ki awaaz mein bolo" (`set_voice`), or the voice chip on the car screen (Sam → each voice → Sam).
  The choice is remembered for the next trip.
- **"Suit up"** (`suit_up`, forced when the words are heard): Trip mode, the route if they named a place, weather at
  the destination (Open-Meteo), one food stop ahead; Evon says it as a 2–3 sentence briefing. No fuel level: Sam can't
  read the car's tank. The car screen shows a "Mission briefing" panel.

## Not done yet
- Slowing the cloned voice down if it sounds rushed.
- An eval of whole conversations in a cloned voice (voice switch mid-trip, suit up, a failed clone).
