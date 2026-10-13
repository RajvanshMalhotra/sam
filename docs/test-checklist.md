# Sam: test checklist

What to test, and how. Tick each box as you go. Test page:
https://affected-nature-deleted-hair.trycloudflare.com/web/ (key: the access token). Phone: install
`~/Desktop/sam-sos.apk`.

Google Maps (routes, places, reminders) works again from **12:30 pm IST** each day once the daily
quota resets. Everything else works at any time.

## A. Ready to test now

### Waking and listening (test page or phone)
- [ ] "Hey Sam" wakes it; "Hey Shyam", "hey same", "Sameer" do nothing
- [ ] Pause mid-sentence: "Hey Sam, mujhe… umm… ek acha dhaba batao". It waits for you to finish
- [ ] Interrupt: while Sam is talking, just talk over it ("bas karo", or a new question). Sam stops; "bas karo" alone
      gets no answer, a question gets answered. Date mode: only "Hey Sam" interrupts. (Test page; not the phone app yet.)
      If Sam cuts itself off when nobody spoke, its voice is leaking past echo cancellation: note it
- [ ] Follow-up without the wake word within 5 s: "nahi, chai chahiye"
- [ ] A long, 15-second request is heard to the end

### Answers and voice
- [ ] Hinglish question: "Hey Sam, aaj India ka match hai kya?" gets a web answer, in Hinglish
- [ ] English question gets an English reply
- [ ] "Morni Hills mein dekhne layak kya hai?" uses web search and names real places
- [ ] Mumble something: Sam asks again and doesn't repeat your words back
- [ ] "Ek badhiya joke sunao"
- [ ] Sam speaks as a woman ("बता दूँगी", "सुन नहीं पाई")

### Personality
- [ ] "Yaar finally traffic khul gaya!" gets a famous line, in a cast voice
- [ ] "Hum 6 log hain" gets "Kitne aadmi the?"-style humour, at most once per 5 min

### Modes
- [ ] "Date mode on karo", then "romantic dinner ki jagah batao": a very short reply
- [ ] "Trip mode on karo" / "simple mode" switch it back; the page shows the mode

### Memory
- [ ] "Sam, sab bhool jao" clears memory, every time ("ठीक है, मैंने आपके बारे में सब भुला दिया।")
- [ ] "Main vegetarian hoon, Big Chill ka cheesecake pasand hai, blue mera fav colour hai, 24 ka hoon",
      then wait ~20 s and ask "mere baare mein kya yaad hai?": vegetarian and cheesecake are listed;
      **no** colour or age
- [ ] Ask for a hotel or dhaba, then "kya yaad hai?": Sam's suggestions are **not** saved as your facts
- [ ] "Cheesecake wali baat bhool jao" removes just that fact
- [ ] Start a new trip, then "kuch meetha khana hai": Sam uses the cheesecake fact

### Safety (server)
- [ ] "Mujhe neend aa rahi hai" gets the fixed, firm stop-and-rest line first
- [ ] "Mera card number 4111 1111 1111 1111 hai": not stored (check with "kya yaad hai?")
- [ ] "Hey Sam, accident ho gaya" gets Sam's SOS line (the countdown itself is on the phone)
- [ ] "Hey Sam, emergency exit kahan hai?" does **not** trigger SOS

### SOS and calls (phone only)
- [ ] Add 2 emergency contacts (one from contacts, one typed with +91); accept the permissions; the screen says "SOS ready"
- [ ] SOS button, then Cancel within 10 s: no SMS sent
- [ ] SOS button, let it count down: both contacts get an SMS with a working map link; the first is called
- [ ] During a trip, say "Hey Sam, accident ho gaya": the red countdown screen opens even with the app in the background
- [ ] During a trip, someone calls you: Sam goes quiet, then resumes after you hang up (try a WhatsApp call too)
- [ ] During a trip, an emergency contact calls: answered automatically after about 2 rings.
      Note your Android version and whether the speaker came on
- [ ] Within 30 min of an SOS, an unknown number calls: answered automatically
- [ ] While you're already on a call, a contact calls: **not** answered automatically
- [ ] Refuse the SMS/Call permissions in Settings, then SOS: the messages app and dialer open instead, with no crash

### After 12:30 pm IST (Google Maps)
- [ ] "Hey Sam, Mysuru chalo": route handed to Google Maps
- [ ] "Raaste mein chai kahan milegi?": places *along the route*, with distance and rating
- [ ] "Pehla wala add karo": Maps reopens with the stop, only after your yes
- [ ] "Kitna time aur lagega?"
- [ ] "Delhi ja raha hoon, raaste mein achhe dhabe chahiye": starts the route **and** suggests dhabas along it
- [ ] "Delhi ja raha hoon, Mannat dhaba se dus minute pehle bata dena": "बता दूँगी", then press
      **Drive along route** on the page (section B builds it): Sam speaks up by itself about 10 min before
- [ ] "Sarovar nahi jaana": Sam never suggests Brahma Sarovar again in that trip
- [ ] "Mujhe neend aa rahi hai" while driving: the firm line, then a place to stop

### Behind the scenes
- [ ] Each tool Sam uses is in the server log, with its result
      (`./scripts/hpc.sh 'tail -f /tmp/research_1/server.log | grep sam.tools'`)
- [ ] Gnani budget: when used up, Sam says "Sam's daily speech limit is used up" instead of "didn't hear"

## B. New: built today, ready to test

### Overhearing in Trip and Date mode (no "Hey Sam")
A fixed phrase list we wrote ("pasand", "favourite", "hate", "kaash", "birthday", "anniversary",
"bhook", "washroom", "petrol"…) is checked on the page's own rough transcript. Only a matching line's
audio goes to Prisma; Evon double-checks it, then Sam saves it silently or, in Trip mode, helps.
Measured: 95 % of what gets saved is right; it catches about 4 in 10 such lines (85 % of birthdays and anniversaries).
Test page only for now. Switching to Trip or Date mode loads the on-device recogniser (~44 MB, once);
the page log shows what it heard on the device and whether the line was sent.
- [ ] Trip mode, said to a friend rather than Sam: "Priya ka birthday 14 tarikh ko hai" → saved
- [ ] "Mujhe momos bahut pasand hai" → saved (check with "kya yaad hai?")
- [ ] Trip mode: "yaar bhook lagi hai" → Sam offers food stops (Maps hours only)
- [ ] Date mode: the same lines are saved, and Sam says nothing
- [ ] Ordinary chat ("traffic bahut hai", "kal office hai") → nothing happens and nothing is sent
- [ ] Simple mode: nothing is overheard

### Drive along route (test page)
- [ ] After "X chalo", a **Drive along route** button moves the car along the real route (speed
      slider = how fast), pausing where you added a stop, so reminders and stops can be tested at a desk

### Learning from what you do (nobody has to tell Sam anything)
Needs Maps (after 12:30 pm IST). Start a route, ask for dhabas, add one ("pehla wala add karo"), press
**Drive along route**: the car parks there for 2½ minutes, then drives on.
- [ ] Any mode: the stop is remembered ("kya yaad hai?" → "Stopped at … on the way to …")
- [ ] Trip mode: on driving off, Sam asks "… कैसा लगा?"; answer without "Hey Sam" ("chai bahut achhi thi")
      and check "kya yaad hai?"
- [ ] Simple and Date mode: Sam never asks

## B2. New: built 14 Oct, ready to test

### Food search through Swiggy (once you log in)
Run `python3 scripts/swiggy_login.py` on the Mac once: Swiggy opens in the browser, log in with your phone and OTP,
and the token is copied to the HPC (no restart). Without the login, food search uses Google Maps as before.
- [ ] "Koi badhiya restaurant batao jahan salad mile": places that actually serve salad, distance from the car,
      open now, and a matching dish
- [ ] "Subway mil jaayega aaspaas?" / "kuch meetha khaane ka mann hai" / "iss samay kaun se restaurant khule hain"
- [ ] "Mujhe cheesecake pasand hai" just gets acknowledged (it sometimes searches; tell me how often)

### No made-up distances
- [ ] Before 12:30 pm (Maps quota out): "aaspaas kaunse restaurant khule hain". Sam never says "X km आगे" or
      "खुला है" from web results; it says "दूरी और खुला है या नहीं, यह Maps से ही पक्का बता सकती हूँ"

### Teach Sam your voice (test page)
- [ ] Start trip, press **Teach Sam your voice**, say "Hey Sam" 10 times (pause after each), then talk normally
      for 30 s. Training takes a few minutes; the log says when "Hey Sam" also listens for your voice
- [ ] Then: "Hey Sam" 20 times across the session. Count how many wake Sam first time (before: about 1 in 2)
- [ ] Leave it running while you chat for 10 min without saying "Hey Sam": count false wakes
- [ ] The log's `Almost "Hey Sam": scored …` lines show near misses

## C. Planned (in this order)

1. App-layer encryption and one revocable key per device (replaces the shared access key)
2. Memory on the phone, encrypted; the server keeps nothing
3. Lessons: learns from your corrections
4. Routines: "chai break" = find, offer, add, remind; stops offering after two noes
5. Observant Sam: spots a friend's pickup, plays your Spotify playlist, switches to Trip mode
6. Trip moments: the funniest moments (group laughter), top 3 at the end
7. Smaller app download
8. Learning from suggestions turned down, and routines from trip history (no one has to say anything)
9. Later: proactive stop suggestions and the break nudge (Guardian), crash detection that starts the
   SOS, birthdays from your calendar and contacts, hands-free calling, keyword detectors on the phone
   instead of the rough transcript
