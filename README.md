<div align="center">

# 🚗 Sam

### Your personal AI co-driver. It hears you, and it knows you.

**A Hinglish voice co-passenger for Indian roads.** Say *"Hey Sam"* and he navigates, finds dhabas along the route,
plays the song from yesterday's drive, orders groceries on the way home, and calls for help if you crash.

[![Watch the demo](docs/media/sam-demo.gif)](docs/media/sam-demo.mp4)

**▶ [Watch the full demo](docs/media/sam-demo.mp4)**

![Android](https://img.shields.io/badge/Android-Kotlin-3DDC84?logo=android&logoColor=white)
![Server](https://img.shields.io/badge/Server-FastAPI-009688?logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Voice](https://img.shields.io/badge/Voice-Gnani.ai-ff6f3c)
![LLM](https://img.shields.io/badge/LLM-Evon%2030B%20on%20H100-8a2be2)

</div>

---

## Why Sam

Drivers in India have their hands on the wheel and their eyes on the road, through traffic, glare and highway nights.
Touchscreens don't fit that. Sam is **voice first**. You talk to him the way you'd talk to a friend in the passenger
seat, in Hindi, English or anything in between, and the screen only confirms what he heard and what he did.

> **"Raaste mein koi achha dhaba batao"**
> 🔊 *"रास्ते में Sadda Punjabi Dhaba 10.7 km आगे है, rating 4.5"*

## ✨ What Sam can do

| | Say | What happens |
|---|---|---|
| 🎵 | *"Sam Kesariya chalao"*, then *"ab woh gaana chalao jo kal fort pe chala tha"* | Plays in your music app, then remembers which song played **where** and plays it again |
| 🍛 | *"Raaste mein koi achha dhaba batao"* | Places **along the route ahead**, from Maps, the web and Swiggy, with names and ratings |
| 🛒 | *"Ghar jaate hue doodh aur bread mangwa do"* → *"haan order kar do"* | An Instamart cart with your usual brands, read back with the total. It orders only after your yes |
| 🆘 | A crash, or the SOS button | *"क्या आप ठीक हैं?"*, then an SMS with your location and nearby hospitals to your family, a speaker call, and a loud call-112 announcement for bystanders |
| ✉️ | *"Jo best hai wo mujhe mail kar do"* | An email with the place's Maps link, sent with one tap |
| 🏨 | *"Vrindavan mein achhe hotels batao"* → *"compare karke batao"* | Hotels with ratings, review counts and price level, compared out loud |

Plus trip planning ("suit up" briefings with distance, time, weather and a stop), calls, WhatsApp and Telegram
messages, a shopping list, Simple / Trip / Date modes, a Guardian that holds Sam's chatter at speed and suggests
breaks, and a cloned voice so Sam can **speak as someone you love**.

## 🧠 How it works

```
 ┌────────────── Android (Kotlin) ──────────────┐            ┌──────────── Server (FastAPI) ────────────┐
 │  "Hey Sam" wake word · mic · GPS · crash      │  WebSocket │  session · tools · memory · guardian      │
 │  one-screen car UI: map + Sam + music         │ ◀────────▶ │                                           │
 │  phone, car stereo (1024×600), Android Auto   │            │  🎙 Gnani Vachana  speech → text           │
 └───────────────────────────────────────────────┘            │  🧠 Evon 30B (vLLM, H100)  thinks          │
                                                              │  🔊 Gnani TTS + voice cloning  speaks      │
                                                              │  🗺 Google Places / Routes · weather · web │
                                                              │  🛵 Swiggy · Instamart · Zomato            │
                                                              └───────────────────────────────────────────┘
```

- **Hears:** Gnani Vachana speech-to-text, with endpointing tuned for Hinglish.
- **Thinks:** Evon (`gnani-evon-v3.3-30B-A3B`), self-hosted on vLLM, with a tool hint from a small classifier.
- **Speaks:** Gnani text-to-speech, including voice cloning recorded live with a consent line.
- **Remembers:** songs, places, visits and preferences in SQLite, so *"wahi wala"* means something.

## 📁 Repository

```
android/   Kotlin app: phone screen, car stereo screen, Android Auto, SOS, crash detection
server/    FastAPI server: session, tools, memory, speech, Guardian
  sam/       the assistant itself
  evals/     whole-conversation evals against the real model
  tests/     unit tests
infra/     HPC and Colab GPU setup for Evon
scripts/   deploy, sync, APK install and demo helpers
docs/      features, benchmarks, plans and specs
```

## 🚀 Getting started

**Server**

```bash
cd server
cat > .env <<'EOF'
SAM_ACCESS_TOKEN=change-me-to-16-plus-chars
SAM_GNANI_API_KEY=...
SAM_GOOGLE_MAPS_API_KEY=...
SAM_LLM_BASE_URL=http://localhost:8000/v1   # Evon on vLLM
EOF
uv sync
uv run uvicorn sam.app:app --host 0.0.0.0 --port 8080
```

**Android**

```bash
cd android
./gradlew installDebug      # then set the server address in Settings
```

**Tests and evals**

```bash
cd server
uv run pytest
uv run python evals/convo.py <label> <runs> <scenario ids...>   # real conversations against Evon
```

## 🧭 Principles

1. **The road comes first.** Nothing on screen competes with driving.
2. **Voice is the hero.** The screen answers to Sam's voice and makes it visible.
3. **Say what happened, never more.** "Route opened" and "ready to send", never "sent" unless it was.
4. **One thing at a time.** One status, one answer, one card.
5. **Personal.** Your car, your people's voices, your apps.

<div align="center">

---

*Built for the Gnani.ai hackathon.* 🇮🇳

</div>
