---
name: Sam
description: A calm in-car desktop for a Hinglish voice co-passenger; folded-silk wallpaper, plum glass, Sam's warm voice.
colors:
  wallpaper-floor: "#140F17"
  plum-glass-notification: "#1B1622"
  plum-glass-dock: "#E6191420"
  plum-glass-chip: "#CC191420"
  plum-scrim-bar: "#CC0E0A12"
  plum-row: "#261E2E"
  plum-field: "#2A2232"
  text-silk: "#F6F1F4"
  text-dim: "#C9BFC8"
  sam-ember: "#F58A3A"
  driver-sky: "#7CC0FF"
  done-mint: "#8FD6A4"
  muted-ash: "#8A8290"
  off-ash: "#6A6270"
  ember-ink: "#1A0E08"
  sos-red: "#E5484D"
  pod-black: "#0B0C10"
  eye-cream: "#FFE9C7"
  eye-ice: "#E4F2FF"
typography:
  clock:
    fontFamily: "Ubuntu, sans-serif"
    fontSize: "64sp"
    fontWeight: 400
    lineHeight: 1
  headline:
    fontFamily: "Ubuntu, sans-serif"
    fontSize: "26sp"
    fontWeight: 700
  number:
    fontFamily: "Ubuntu, sans-serif"
    fontSize: "22sp"
    fontWeight: 700
  voice:
    fontFamily: "Ubuntu, sans-serif"
    fontSize: "20sp"
    fontWeight: 400
    lineHeight: 1.15
  title:
    fontFamily: "Ubuntu, sans-serif"
    fontSize: "17sp"
    fontWeight: 500
  label:
    fontFamily: "Ubuntu, sans-serif"
    fontSize: "15sp"
    fontWeight: 500
  body:
    fontFamily: "Ubuntu, sans-serif"
    fontSize: "15sp"
    fontWeight: 400
  fact:
    fontFamily: "Ubuntu, sans-serif"
    fontSize: "14sp"
    fontWeight: 400
rounded:
  level: "2dp"
  handle: "8dp"
  field: "12dp"
  row: "14dp"
  slot: "16dp"
  hint: "18dp"
  card: "20dp"
  notification: "22dp"
  pill: "24dp"
  full: "999dp"
spacing:
  xs: "4dp"
  sm: "8dp"
  md: "12dp"
  lg: "16dp"
  touch: "48dp"
components:
  pill-primary:
    backgroundColor: "{colors.sam-ember}"
    textColor: "{colors.ember-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "0 18dp"
    height: "48dp"
  pill-start:
    backgroundColor: "{colors.sam-ember}"
    textColor: "{colors.ember-ink}"
    rounded: "{rounded.pill}"
    height: "60dp"
    width: "240dp"
  pill-sos:
    backgroundColor: "{colors.sos-red}"
    textColor: "#FFFFFF"
    rounded: "{rounded.pill}"
    padding: "0 18dp"
    height: "48dp"
  chip-state:
    backgroundColor: "{colors.plum-glass-chip}"
    textColor: "{colors.text-silk}"
    typography: "{typography.label}"
    rounded: "{rounded.card}"
    padding: "0 16dp 0 14dp"
    height: "48dp"
  chip-icon:
    backgroundColor: "{colors.plum-glass-chip}"
    textColor: "{colors.text-silk}"
    rounded: "{rounded.full}"
    padding: "12dp"
    size: "48dp"
  chip-icon-muted:
    backgroundColor: "{colors.sam-ember}"
    textColor: "{colors.ember-ink}"
    rounded: "{rounded.full}"
    size: "48dp"
  notification:
    backgroundColor: "{colors.plum-glass-notification}"
    textColor: "{colors.text-silk}"
    rounded: "{rounded.notification}"
    padding: "14dp 16dp 4dp 16dp"
  place-row:
    backgroundColor: "{colors.plum-row}"
    textColor: "{colors.text-silk}"
    rounded: "{rounded.row}"
    padding: "8dp 8dp 8dp 14dp"
  dock:
    backgroundColor: "{colors.plum-glass-dock}"
    rounded: "{rounded.pill}"
    padding: "8dp 6dp"
  dock-slot:
    rounded: "{rounded.slot}"
    padding: "6dp"
    size: "60dp"
  edge-handle:
    backgroundColor: "{colors.plum-glass-chip}"
    rounded: "{rounded.handle}"
    width: "14dp"
    height: "96dp"
  hint:
    backgroundColor: "{colors.plum-glass-chip}"
    textColor: "{colors.text-silk}"
    typography: "{typography.fact}"
    rounded: "{rounded.hint}"
    padding: "8dp 16dp"
  settings-card:
    backgroundColor: "{colors.plum-glass-dock}"
    rounded: "{rounded.card}"
    padding: "20dp"
  settings-field:
    backgroundColor: "{colors.plum-field}"
    textColor: "#FFFFFF"
    rounded: "{rounded.field}"
    padding: "0 16dp"
    height: "56dp"
  settings-button-quiet:
    backgroundColor: "{colors.plum-field}"
    textColor: "#FFFFFF"
    rounded: "{rounded.slot}"
    height: "56dp"
  settings-button-accent:
    backgroundColor: "{colors.sam-ember}"
    textColor: "{colors.ember-ink}"
    rounded: "{rounded.slot}"
    height: "64dp"
---

# Design System: Sam

## Overview

**Creative North Star: "The Quiet Desktop"**

Sam's screen is a desktop, not an app: a folded-silk wallpaper fills the glass, a few dark plum chips float at the top, a dock waits off the left edge, and Sam speaks through a notification that drops in under the top bar and leaves on its own. Native Android, views built in code (`CarActivity`, `Dock`, `EdgeDock`, `SamPod`); the same world runs on a phone on a dashboard mount (upright or sideways) and on a 1024x600 aftermarket stereo. The driver lives in Google Maps; this is home, and the dock follows them over Maps behind a handle on the screen's edge.

Density is deliberately near zero. At rest the wallpaper is almost alone: a state chip, three round controls, a time, one hint line. Everything else appears in response to voice or touch and goes away by itself (dock after 6 s, notification 9 s after Sam finishes, 90 s if it holds something to tap). Colour on the chrome is reserved for meaning: Sam's ember orange for his voice and for the one action that matters, the driver's sky blue while the driver talks, mint for something done, red for SOS.

The world draws two warm/cool voices through every Sam-shaped element: the level line, the state dot, the pod's rim, the pod's eyes.

**Key Characteristics:**
- Wallpaper first: generated folded-silk ribbons, a day cut and a night cut chosen by the real sun's elevation (night below -4 degrees), crossfaded.
- Dark plum glass for every surface, opaque enough to read on any part of the wallpaper; the notification is fully opaque.
- The Ubuntu face in four weights, with the system Devanagari font as fallback for Hinglish.
- Pill and full-round silhouettes; every control at least 48dp.
- Motion only where it means something: drops, slides, a crossfade, the pod's eyes; all collapse to 0 ms when the system disables animations.

## Colors

A dark plum neutral world lit by one warm voice and one cool voice; colour on the chrome is semantic, never decorative.

### Primary
- **Sam's Ember** (`sam-ember`): Sam's voice. The level line while he speaks, the state dot while he speaks, the primary pill ("Start Sam", "Go", "Stop here"), the distance figure in a briefing, the drawn rating star, the mute chip's fill when muted. It is also the brightest ribbon tone in the day wallpaper (`#F58A3A` sits in the ribbon stops), so the voice colour belongs to the world rather than sitting on top of it. Text on ember is always **Ember Ink** (`ember-ink`).

### Secondary
- **Driver's Sky** (`driver-sky`): the driver's voice. The level line and state dot while Sam listens. Never used for an action.

### Tertiary
- **Done Mint** (`done-mint`): the check and line of what Sam actually did ("Route to Mysuru opened in Maps") and the "ready" state dot. The build carries it twice, as `READY` and `GO`, with one value.
- **SOS Red** (`sos-red`): the SOS pill only, top bar and settings.

### Neutral
- **Wallpaper Floor** (`wallpaper-floor`): the root and window background behind the wallpaper, seen only while it loads or crossfades.
- **Plum Glass, Notification** (`plum-glass-notification`): Sam's notification, fully opaque so nothing shows through what he says.
- **Plum Glass, Dock** (`plum-glass-dock`, 90% alpha): the dock and the settings cards.
- **Plum Glass, Chip** (`plum-glass-chip`, 80% alpha): the state chip, mute and settings circles, the hint, the edge handle.
- **Plum Scrim** (`plum-scrim-bar`, 80% alpha): the top bar is not a slab but a vertical gradient from this scrim to transparent, so the wallpaper runs to the top edge.
- **Plum Row** (`plum-row`): a tappable place row inside the notification, one step lighter than the notification.
- **Plum Field** (`plum-field`): settings inputs and quiet buttons.
- **Silk Text** (`text-silk`): primary text and icons on every dark surface; a faintly warm near-white.
- **Dim Text** (`text-dim`): the notification title ("Sam, as Papa"), Sam's transcript of what he heard, facts, Close, settings notes.
- **Ash** (`muted-ash`, `off-ash`): state dot when muted and when Sam is off or disconnected.

### Sam's pod (private palette)
The pod has its own small palette and does not reuse the ember/sky tokens: a **Pod Black** disc (`pod-black`), **Eye Cream** eyes while ready, thinking or speaking (`eye-cream`), **Eye Ice** while listening (`eye-ice`), dim `#5C5F68` eyes when off or muted, a rim of white at 13% that turns `#6FB7FF` at 50% while listening, and Papa's specs stroked in Eye Cream at 60%. The pod keeps the warm/cool grammar in paler, eye-like tints.

### Named Rules
**The Two Voices Rule.** Warm is Sam, cool is the driver, and nothing else is coloured warm or cool on the chrome. A new indicator of who is speaking uses `sam-ember` or `driver-sky`; a new action uses ember only if it is the one thing to tap.

**The Never-By-Colour-Alone Rule.** Every coloured state also says itself in words: the state dot sits beside "Sam is ready / listening / off", the level line sits under the notification title, done-mint carries a check and a sentence.

## Typography

**Display Font:** Ubuntu (bundled in assets, Ubuntu Font Licence), system sans-serif fallback
**Body Font:** Ubuntu Regular, system Devanagari via fallback for Hindi
**Label Font:** Ubuntu Medium

**Character:** a humanist desktop face with rounded terminals; friendly at arm's length, and the Ubuntu reference is the world itself. Hindi falls back to the phone's own Devanagari so Sam's Hinglish answers read naturally in both scripts.

### Hierarchy
- **Clock** (Regular 400, 64sp, no font padding): the large time on the wallpaper, upright only; its date beneath in Label Medium 17sp ("Wednesday 21 October").
- **Headline** (Bold 700, 26sp): the briefing's destination. Bold also sets the SOS pill and the 20sp "Start Sam" pill.
- **Number** (Bold 700, 22sp, ember): the briefing's distance, bottom-aligned with the headline.
- **Voice** (Regular 400, 20sp, line spacing 1.15, autosizes 15 to 21sp, max 5 lines): what Sam says in the notification. While he is thinking it shows the driver's words in quotes, in dim text.
- **Title** (Medium 500, 17sp): a place name in a row.
- **Label** (Medium 500, 15 to 16sp): state chip, top-bar date and time, notification title, pills (16sp), Close; action line at 14sp in mint.
- **Body / Fact** (Regular 400, 14 to 16sp): briefing facts (15sp dim), place facts (14sp dim), hint (14sp), the welcome line (16sp).

### Named Rules
**The One Face Rule.** Everything on the desktop, dock and notification is Ubuntu through `SamType`; weights do the hierarchy (Regular, Medium, Bold), never a second family.

## Layout

Full-bleed: system bars hidden (swipe to reveal), the wallpaper runs under any display cutout, the screen stays on. Device class is a single test: **wide** when `screenWidthDp > screenHeightDp` (sideways phone, stereo), otherwise **upright**.

- **Top bar** (both): padding 10dp top, 12dp sides, 18dp bottom; a 48dp-high state chip at start; at end mute (48dp circle), SOS pill, gear (48dp circle), 8dp apart.
- **Time:** wide puts "Wed 21 Oct   02:00" centred in the top bar (Label 15sp). Upright has no room there: the bar's clock is hidden and a 64sp clock with its date sits on the wallpaper, centred, 84dp from the top; it fades out (180 ms) while the notification is up and back (300 ms) when it leaves.
- **Notification:** 72dp from the top, centred; 520dp wide when wide, full width minus 12dp margins upright.
- **Dock:** start edge, vertically centred, 12dp in, nudged 36dp down to clear the bar; hidden off-screen (its own width + 24dp) until a tap.
- **Hint:** bottom centre, 28dp up, visible only when Sam runs and both notification and dock are away.
- **Welcome (Sam off):** a 240x60dp "Start Sam" pill and a 300dp-wide line, centred on the wallpaper.
- **Rhythm:** 4 / 8 / 12 / 16dp steps carry most spacing (8dp between top-bar controls and rows, 12dp outer margins, 16dp surface padding). Every tap target is at least 48dp; dock slots are 60dp.
- **Settings:** a scrolling column on the night wallpaper, 16dp side padding, 64dp header, cards stacked 14dp apart, a 64dp "Save and start Sam" button pinned below the scroll with 16dp margins (the stereo is only 600px tall).

## Elevation & Depth

Depth comes from the wallpaper's own folds and from surfaces that are darker and more opaque than anything behind them. Two Android elevations exist: the notification (14dp) and the dock (12dp), both platform shadows. Chips and the hint are flat glass. Wallpaper-borne text that has no chip (the welcome line) carries a soft text shadow (8dp blur, 1dp down, black 40%) for legibility. The ribbons themselves cast soft shadows on each other in `wallpaper.py`; that is the world's native depth.

### Named Rules
**The Opaque Voice Rule.** What Sam says sits on the fully opaque notification surface. Translucency is for chrome (dock 90%, chips 80%), never for his words.

## Shapes

Soft and round throughout. Controls are pills (24dp) or full circles (mute, gear, the state dot, Sam's pod, which is a capsule with fully rounded ends). Containers step down in radius as they nest: notification 22dp, dock 24dp, place row 14dp inside the notification, dock slots 16dp. The hint is 18dp, the state chip 20dp, settings cards 20dp, settings fields 12dp, settings buttons 16dp. The edge handle is a 14x96dp bar with 8dp corners. Borders are rare and hairline: the dock has a 1dp white stroke at 14%, the edge handle 1dp at 25%, dock sections are split by 28x1dp white dividers at 12%.

## Components

### Pills (buttons)
Confident and few. Ubuntu Medium 16sp, 18dp side padding, 48dp minimum in both axes, 24dp radius.
- **Primary:** ember fill, ember-ink text. "Go" / "Stop here" in place rows; label becomes "Starting…" after a tap until Maps actually opens.
- **Start:** the same pill at 240x60dp, Bold 20sp; "Set up Sam" before a token exists.
- **SOS:** red fill, white Bold text, always present in the top bar.
- No pressed-state drawable on the desktop pills; settings buttons have `stateListAnimator` removed and the accent has a disabled fill (`#5B6472`).

### Top-bar chips
- **State chip:** 80% plum glass, 20dp radius, 10dp state dot then label ("Sam is ready"). Dot: off-ash when off or disconnected, muted-ash when muted, sky listening, ember speaking, white thinking, mint ready. A polite live region; tapping it talks to Sam or starts him.
- **Mute:** 48dp circle; mic icon in silk on glass; muted turns the circle ember with an ink mic-off icon.
- **Settings:** 48dp glass circle with a gear in silk.

### Sam's notification (signature)
An opaque plum card (22dp radius, 14dp elevation) that drops from the top bar while Sam listens, thinks or speaks.
- **Head:** the 40dp pod, then the dim label title ("Sam", "Sam, as Papa") with the **level line** 6dp below it.
- **Level line:** a 3dp track, the line centred and 2dp-rounded, width 6% to 100% of the track following the voice level; sky while the driver talks, ember while Sam does; hidden otherwise.
- **Body:** Sam's words (Voice style), or the driver's words in quotes while thinking.
- **Extra:** a briefing (headline destination with ember km, dim facts, an optional stop row) or up to three place rows (title, facts with a drawn ember star, ember "Go" pill).
- **Action line:** mint check plus mint label for what was done.
- **Close:** a centred 48dp-high dim label row, shown only when the card holds something to tap.
- **Motion:** in from -40dp and transparent over 260 ms, decelerate (factor 2); out to -30dp over 220 ms. Touching it restarts its hide timer.

### Dock
A vertical capsule of 90% plum glass, 24dp radius, hairline stroke, 12dp elevation. Sam's 56dp pod at the top (tap talks to him), a divider, the driver's apps (up to six, defaults Maps, Phone, music) in 60dp slots with the apps' own icons, then a divider and "Show apps" (a tinted grid icon) to add one. Long-press an app on the desktop to take it off (a confirm dialog). Slides in from the left over 240 ms, out over 200 ms, decelerate; hides itself after 6 s or after an app opens. Hidden from accessibility while away.

### Edge dock (over Maps and any app)
While Sam runs and his home isn't in front, an overlay window holds a 14x96dp glass handle on the left edge, vertically centred, 4dp in. While Sam listens, thinks or speaks the handle becomes his 52dp pod, so the driver sees him without leaving the map. A tap slides out the same dock (from -120dp over 220 ms), not editable; the pod there opens Sam's home. It collapses after 6 s, a tap outside, or an app opening.

### Sam's pod
A dark capsule with two rounded-rectangle eyes. Eyes widen while listening (112% open, ice), glance up and aside to think, squint now and then while speaking (sin-timed), close to a slit when off, half-close when muted. Glow is a 9dp blur under the eyes when active. Wearing a loved one's voice, he wears their specs. Idle, he is perfectly still: it redraws only while settling a state change or speaking.

### Hint
One quiet line on 80% glass, 18dp radius, Body 14sp: "Say “Hey Sam”, or tap anywhere for your apps". Fades over 300 ms.

### Settings
The same world in XML: night wallpaper behind, 90% plum cards (20dp radius, 20dp padding), titles 20sp, dim 14sp notes, 56dp fields and quiet buttons on plum-field, red SOS button (64dp, 22sp), ember "Save and start Sam". The voice section uses an ember 12dp-radius card for the consent line the person reads aloud.

### Motion summary
Wallpaper day/night: fade out 400 ms, swap, fade in 900 ms. Notification 260/220 ms, dock 240/200 ms, edge dock 220 ms, clock 180/300 ms, hint 300 ms; all decelerating. Every animation checks `ValueAnimator.areAnimatorsEnabled()` and becomes instant when the system turns animations off.

## Do's and Don'ts

### Do:
- **Do** let the wallpaper own the first viewport: new desktop elements appear on demand and leave by themselves.
- **Do** put any new surface on plum glass at the existing opacities (notification `#1B1622` opaque, dock 90%, chips 80%) so it reads on every ribbon of both wallpapers.
- **Do** keep warm for Sam and cool for the driver (The Two Voices Rule), and pair every colour state with words.
- **Do** set all desktop text in Ubuntu via `SamType`, and test Hinglish strings in both scripts.
- **Do** make every control at least 48dp, and gate every animation on `areAnimatorsEnabled()`.
- **Do** keep claims honest in the UI: "Starting…" until Maps opens, mint only for what actually happened.
- **Do** regenerate wallpapers with `android/tools/wallpaper.py` (ribbons over a diagonal ground, grain to prevent banding) rather than hand-editing the webp files.

### Don't:
- **Don't** put Sam's words on a translucent surface (The Opaque Voice Rule).
- **Don't** use ember for decoration or for more than the one action in view; it is Sam's voice.
- **Don't** add a second type family to the desktop.
- **Don't** add a persistent app bar, labels under dock icons or a permanently visible dock; the dock hides until tapped.
- **Don't** animate an idle Sam; the pod moves only when something changes or he speaks.
- **Don't** reach for the earlier rejected worlds: teal-on-dark card kits, Indian road-signage stones, a flat illustrated road with a car seen from behind.

## Known inconsistencies in the build

Recorded so they are fixed, not copied:
- **Settings type:** `styles.xml` and `activity_main.xml` set titles and buttons in `sans-serif-medium` (Roboto), not Ubuntu; only `VoiceSection` uses `SamType`.
- **Settings white:** settings text is pure `#FFFFFF`; the desktop's silk text is `#F6F1F4`.
- **Off-palette greys:** `VoiceSection` uses a cool grey `#A2A8AD` for notes and `#1A1206` for ink (desktop uses `text-dim` `#C9BFC8` and `ember-ink` `#1A0E08`); the disabled accent button is a blue-grey `#5B6472`.
- **Two near-identical plums:** place rows `#261E2E` and settings fields `#2A2232`.
- **One green, two names:** `READY` and `GO` are both `#8FD6A4`.
- **Duplicated tokens:** the desktop palette lives as constants in `CarActivity`, `Dock` and `EdgeDock` rather than in `colors.xml`; `colors.xml` holds a partial copy.
- **Radius drift:** the consent-line card in settings is 12dp while settings buttons are 16dp; the state chip is 20dp while pills are 24dp.
- **Top bar:** the contract names a slim top bar; the build ships a scrim gradient with floating chips, which reads as a bar only over light wallpaper.
- **Developer toggle:** "Developer ▸" uses a text glyph as an arrow.
