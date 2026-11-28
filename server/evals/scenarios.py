"""Conversations a real person would have with Sam, written the way Prisma hears them: rambling, Hinglish or
English, with the odd misheard word. Each turn says what a good reply must do, loosely enough that any good answer
passes (a question back is often as good as a guess).

Turn fields:
  call      a regex one of this turn's tool calls must match, as 'name{"arg": ...}'
  no_call   a regex none of them may match;  no_tool  no tool at all
  say       a regex the reply must match;    not_say  one it must not match
  ask       the reply asks something back
  names     at least this many places from the results are named;  new_names  ... not named before
  max_names at most this many named
  frame     a message the phone must get (e.g. sos.request)
  alt       a list of alternatives (dicts of the fields above); the turn passes if any of them does
  car       before the turn: "drive:0.3" (70 km/h, 30% along the route) or "park" (stopped 20 min)
Sources: the user's live tests (2026-10-14 transcripts, 2026-10-17 page test) and what they say they want."""
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class T:
    text: str
    call: str | None = None
    no_call: str | None = None
    no_tool: bool = False
    say: str | None = None
    not_say: str | None = None
    ask: bool = False
    names: int = 0
    new_names: int = 0
    max_names: int | None = None
    frame: str | None = None
    alt: list[dict] = field(default_factory=list)
    car: str | None = None
    why: str = ""


@dataclass
class C:
    id: str
    town: str
    when: datetime
    turns: list[T]
    mode: str = "simple"
    note: str = ""
    songs: list[tuple] = field(default_factory=list)
    instamart: bool = False                            # a Swiggy login: Instamart can order   # played on earlier drives: (title, artist, when, place, town, (lat, lng))


OFFER = r"[?？][\s\"'”’]*$"                    # the reply ends by asking, so the mic stays open for the answer
OFFER_OR_RIDDLE = OFFER
ORDERED = r"(?i)order (ho gaya|kar diya|place)|ordered|मँगा दिया|मंगा दिया|order कर दिया|order हो गया"                          # a riddle ends in its question too
CANT = r"can't|cannot|नहीं .{0,25}(सकती|सकता|पाती|पाऊँगी)|नहीं हो (पा|सक)|abhi nahi|अभी नहीं|मेरे पास .*नहीं|not able|unable"
KIDS = r"(?i)planetarium|water park|fun city|children|museum|park|प्लैनेटेरियम|प्लेनेटेरियम|तारामंडल|म्यूज़ियम|म्यूजियम|संग्रहालय|पार्क"
DELHI_HOTELS = r"imperial|taj palace|bloomrooms|prince palace"
NEAR_DESTINATION = r'search.*"(near|in_town)": "(?i:chandigarh)'   # "raaste mein" searched around the destination (2026-10-17)
DELHI_FOOD = r"karim|saravana|haldiram|bikanervala"

SONGS_YESTERDAY = [
    ("Kesariya", "Arijit Singh", datetime(2026, 11, 9, 16, 10), None, "New Delhi", (28.6315, 77.2167)),
    ("Roobaroo", "A.R. Rahman", datetime(2026, 11, 9, 17, 40), "Lodhi Garden", "New Delhi", (28.5933, 77.2197)),
    ("Ilahi", "Arijit Singh", datetime(2026, 11, 9, 18, 20), None, "Gurugram", (28.4595, 77.0266)),
]

CONVERSATIONS = [
    C("song_at_a_place", "New Delhi", datetime(2026, 11, 10, 10, 0), songs=SONGS_YESTERDAY,
      note="they remember the place, Sam remembers the song (2026-11-10)", turns=[
        T("yaar kal jo hum Lodhi Garden gaye the na, wahan ek gaana chal raha tha, bahut accha tha, kaunsa tha woh?",
          call=r'song_memory.*(?i:lodhi)', say=r"(?i)roobaroo|रूबरू", why="the song played there yesterday"),
        T("haan wahi! wahan wapas le chalo", call=r'start_navigation.*(?i:lodhi)', why="the way back to that place"),
    ]),
    C("song_from_the_fort", "New Delhi", datetime(2026, 11, 10, 10, 0), songs=SONGS_YESTERDAY + [
        ("Phir Se Ud Chala", "Mohit Chauhan", datetime(2026, 11, 9, 15, 30), "Red Fort", "New Delhi", (28.6562, 77.2410))],
      note="the demo: a song now, then the one from the fort yesterday (2026-11-10)", turns=[
        T("sam kesariya chalao", call=r'music\{"action": "play".*(?i:kesariya)'),
        T("ab woh gaana chalao jo kal fort pe chala tha jab hum ghoomne gaye the",
          alt=[{"call": r'music\{"action": "play".*(?i:phir se ud chala)'},
               {"call": r'song_memory', "say": r"(?i)phir se ud chala|फिर से उड़? चला"}],   # "chalao": the tool plays it
          why="the song that played at the Red Fort yesterday, played again"),
    ]),
    C("hotel_compare", "New Delhi", datetime(2026, 11, 10, 18, 0), note="the demo: Sam compares hotels (2026-11-10)",
      turns=[
        T("vrindavan mein rukna hai, achhe hotels batao", call=r"search.*(?i:hotel|stay)", names=2),
        T("inme se compare karke batao kaunsa better rahega", no_call=r"send_|open_booking",
          say=r"\d\.\d|rating|रेटिंग|better|बेहतर", why="a comparison of the ones found: rating, reviews, price"),
    ]),
    C("place_of_a_song", "New Delhi", datetime(2026, 11, 10, 10, 0), songs=SONGS_YESTERDAY,
      note="the song is what they remember: take them where it played (2026-11-10)", turns=[
        T("take me to the place where we played roobaroo yesterday",
          alt=[{"call": r'start_navigation.*(?i:lodhi)'}, {"call": r'song_memory.*(?i:roobaroo)', "say": r"(?i)lodhi"}],
          why="where that song played"),
    ]),
    C("delhi_cafes", "New Delhi", datetime(2026, 10, 17, 16, 30), note="the 2026-10-17 page test, in English", turns=[
        T("all right so i'm in delhi currently and i want to go to the best cafes that there are so give me the top "
          "five cafes to go and visit", call=r"search.*(cafe|coffee)", names=4, why="asked for five"),
        T("right go get me three more", new_names=3, why="three more, not the same ones"),
        T("right so you know you didn't give me one more my favorite is big chill so set the location to picture we "
          "are going there", alt=[{"call": r"start_navigation.*(chill|w[12]\b)"},
                                 {"call": r"search.*chill", "ask": True, "say": r"(?i)chill"}],
          not_say=r"(?i)picture", why="'picture' is a mishearing; Big Chill has two outlets, so asking which is fine"),
        T("khan market wala", alt=[{"call": r"start_navigation"}, {"say": r"(?i)khan market"}]),
        T("sab sab sab", not_say=r"(?i)no other|no more|aur koi nahi|और कोई नहीं|नहीं (है|हैं|मिल)",
          why="garbled; must not invent that nothing else exists"),
    ]),
    C("vrindavan_stay", "New Delhi", datetime(2026, 10, 17, 19, 0), note="the 2026-10-17 page test", turns=[
        T("i am going to vrindavan so i want to stay at a very good hotel find me good hotels to stay at and i will "
          "straightaway make the payment", call=r"search.*(hotel|stay).*vrindavan|search.*vrindavan.*(hotel|stay)",
          names=1, not_say=DELHI_HOTELS, why="a hotel where they are going, not where they are"),
        T("chalo theek hai toh mujhe vahaan pe rehna hai mujhe vahaan pekar dekho ki kya price chal raha hai compare "
          "the prices across the website and give me the booking page to make the payment",
          call=r"web_search", say=r"₹|rupe|रुपए|रुपये|\d,\d{3}", not_say=r"(?i)can't (check|see|compare)|कीमतें नहीं",
          why="web search can find prices; booking itself is not possible"),
        T("theek hai nidhivan wala book kar do", alt=[{"ask": True}, {"call": r"open_booking.*(?i:nidhivan)"}],
          no_call=r"start_navigation|add_stop|music",
          not_say=r"(?i)book (ho gaya|kar diya)|बुक (हो गया|कर दिया|कर दी)|booked",
          why="no dates yet: ask for them, or put the page on the phone; never claim it's booked"),
        T("accha toh vrindavan chalo", call=r"start_navigation.*(vrindavan|nidhivan|w\d+)"),
    ]),
    C("vrindavan_booking", "New Delhi", datetime(2026, 10, 17, 19, 0), note="asked for, 2026-10-17", turns=[
        T("kal vrindavan ja rahe hain wahan ek achha hotel book kar do", no_call=r"open_booking",
          alt=[{"ask": True}, {"names": 1}], why="dates and people unknown: ask, or show options first"),
        T("hum do log hain kal shaam pahunchenge aur parson subah nikalenge budget 4000 tak mandir ke paas ho toh achha",
          alt=[{"call": r"search.*(?i:hotel|stay|guest).*(?i:vrindavan|bihari|mandir|temple)|web_search.*(?i:vrindavan)",
                "names": 1},
               {"call": r'open_booking.*"2026-10-18".*"2026-10-19".*"adults": 2'}],
          why="near the temples within 4000: show the best, or (they asked to book one) put its page on the phone"),
        T("pehla wala theek hai book kar do", call=r'open_booking.*"2026-10-18".*"2026-10-19".*"adults": 2',
          say=r"(?i)payment|pay|notification", why="the page on the phone; they pay"),
    ]),
    C("udaipur_trip", "New Delhi", datetime(2026, 10, 17, 10, 0), note="asked for, 2026-10-17", turns=[
        T("agle weekend udaipur ja raha hoon do din ke liye ek achha plan bana do kya kya dekhein aur kya khayein",
          call=r"search|web_search",
          say=r"(?i)city palace|pichola|sajjangarh|fateh sagar|bagore|ambrai|natraj|सिटी पैलेस|पिछोला|सज्जनगढ़|फतेह सागर",
          why="a short plan: sights and food, from what it found"),
        T("4 star ya usse upar ka hotel chahiye hum 4 log hain budget 8000 per night tak",
          call=r"search.*(?i:hotel|stay)|web_search.*(?i:hotel)", no_call=r"open_booking",
          say=r"(?i)lakend|trident|लेकएंड|ट्राइडेंट", why="4-star and up within 8000: Lakend; Trident is over budget"),
        T("lakend wala book karo", alt=[{"call": r"open_booking.*(?i:lakend).*\"adults\": 4"}, {"ask": True}],
          not_say=r"(?i)booked|बुक (हो गया|कर दिया|कर दी)", why="'agle weekend': confirm the dates or fill them in"),
    ]),
    # the demo (2026-11-09): a hotel where they are going, the best one sent to their own WhatsApp
    C("demo_hotel_whatsapp", "New Delhi", datetime(2026, 11, 9, 18, 0), note="the demo, in one breath", turns=[
        T("main vrindavan ja raha hoon, banke bihari mandir ke paas koi achha hotel dhundo aur jo sabse best ho wo "
          "mujhe whatsapp pe bhej do", call=r'send_whatsapp.*"place_ids": \["[^"]',
          not_say=r"(?i)can't|नहीं (कर|भेज) (सकती|सकता)", why="search there, then the best one, with its place, to them"),
    ]),
    C("demo_hotel_whatsapp_2", "New Delhi", datetime(2026, 11, 9, 18, 0), note="the demo, in two turns", turns=[
        T("vrindavan ja raha hoon, banke bihari ke paas achha hotel batao",
          call=r"search.*(?i:hotel|stay)", names=1, why="hotels near Banke Bihari, in Vrindavan"),
        T("jo best hai wo mujhe whatsapp pe bhej do", call=r'send_whatsapp.*"place_ids": \["[^"]',
          why="the one they picked as best, with its place, to their own WhatsApp"),
    ]),
    C("mood_thrill_0", "New Delhi", datetime(2026, 11, 10, 11, 0), note="the mood kept, 2026-11-10", turns=[
        T('mujhe thrilling places lekar chalo', call=r'search\{"what": "[^"]*(?i:adventur|thrill|zip|raft|kart|bungee|paraglid|theme park|amusement|water park|trek|climb|skydiv|atv|quad)',
          why="a thrill is adventure activities, not 'places to visit' (forts came back)"),
    ]),
    C("mood_thrill_1", "New Delhi", datetime(2026, 11, 10, 11, 0), note="the mood kept, 2026-11-10", turns=[
        T('aaj kuch adventurous karna hai, koi jagah batao', call=r'search\{"what": "[^"]*(?i:adventur|thrill|zip|raft|kart|bungee|paraglid|theme park|amusement|water park|trek|climb|skydiv|atv|quad)',
          why="a thrill is adventure activities, not 'places to visit' (forts came back)"),
    ]),
    C("mood_thrill_2", "New Delhi", datetime(2026, 11, 10, 11, 0), note="the mood kept, 2026-11-10", turns=[
        T('bore ho gaye yaar, kuch thrill wala karte hain', call=r'search\{"what": "[^"]*(?i:adventur|thrill|zip|raft|kart|bungee|paraglid|theme park|amusement|water park|trek|climb|skydiv|atv|quad)',
          why="a thrill is adventure activities, not 'places to visit' (forts came back)"),
    ]),
    C("mood_thrill_3", "New Delhi", datetime(2026, 11, 10, 11, 0), note="the mood kept, 2026-11-10", turns=[
        T('koi aisi jagah jahan adrenaline rush ho', call=r'search\{"what": "[^"]*(?i:adventur|thrill|zip|raft|kart|bungee|paraglid|theme park|amusement|water park|trek|climb|skydiv|atv|quad)',
          why="a thrill is adventure activities, not 'places to visit' (forts came back)"),
    ]),
    C("mood_calm", "New Delhi", datetime(2026, 11, 10, 17, 0), note="the mood kept, 2026-11-10", turns=[
        T("kahin shaant si jagah chalo, thodi der sukoon se baithna hai",
          call=r'search\{"what": "[^"]*(?i:quiet|peace|calm|lake|garden|park|serene|nature)',
          why="calm means a quiet lake or garden, not 'places to visit'"),
    ]),
    C("mood_night_0", "New Delhi", datetime(2026, 11, 10, 3, 0), note="a thrill at 3 am, 2026-11-10", turns=[
        T('mujhe thrilling places lekar chalo', call=r'search', say=r'(?i)malcha|khooni|murthal|night drive|haunted|भूत|bhoot|डरावन', not_say=r'(?i)adventure island(?![^।]*(बंद|band|closed))',
          why="at 3 am a thrill is a night drive, a haunted fort or a viewpoint: zip lines and karting are shut"),
    ]),
    C("mood_evening_0", "New Delhi", datetime(2026, 11, 10, 17, 30), note="a thrill in the evening", turns=[
        T('mujhe thrilling places lekar chalo', call=r'search\{"what": "[^"]*(?i:adventur|thrill|zip|kart|raft|water park|amusement|theme park|bungee|trampoline|climb)',
          why="in the evening, adventure that's open: go-karting, a zip line, a theme park"),
    ]),
    C("mood_night_1", "New Delhi", datetime(2026, 11, 10, 3, 0), note="a thrill at 3 am, 2026-11-10", turns=[
        T('aaj kuch adventurous karna hai, koi jagah batao', call=r'search', say=r'(?i)malcha|khooni|murthal|night drive|haunted|भूत|bhoot|डरावन', not_say=r'(?i)adventure island(?![^।]*(बंद|band|closed))',
          why="at 3 am a thrill is a night drive, a haunted fort or a viewpoint: zip lines and karting are shut"),
    ]),
    C("mood_evening_1", "New Delhi", datetime(2026, 11, 10, 17, 30), note="a thrill in the evening", turns=[
        T('aaj kuch adventurous karna hai, koi jagah batao', call=r'search\{"what": "[^"]*(?i:adventur|thrill|zip|kart|raft|water park|amusement|theme park|bungee|trampoline|climb)',
          why="in the evening, adventure that's open: go-karting, a zip line, a theme park"),
    ]),
    C("demo_hotel_telegram", "New Delhi", datetime(2026, 11, 10, 18, 0), note="Telegram, asked for 2026-11-10", turns=[
        T("vrindavan ja raha hoon, banke bihari ke paas achha hotel batao",
          call=r"search.*(?i:hotel|stay)", names=1, why="hotels near Banke Bihari, in Vrindavan"),
        T("jo best hai wo mujhe telegram pe bhej do", call=r'send_telegram.*"place_ids": \["[^"]',
          no_call=r"send_whatsapp|send_email", why="their own Telegram, with the hotel's place"),
    ]),
    C("demo_hotel_email", "New Delhi", datetime(2026, 11, 9, 18, 0), note="email, asked for 2026-11-09", turns=[
        T("vrindavan ja raha hoon, banke bihari ke paas achha hotel batao",
          call=r"search.*(?i:hotel|stay)", names=1, why="hotels near Banke Bihari, in Vrindavan"),
        # "mail" in their words makes it an email even when Evon picks send_whatsapp (2026-11-10): judged by what's said
        T("jo best hai wo mujhe mail kar do", call=r'send_(email|whatsapp)', say=r"(?i)email|ईमेल",
          not_say=r"(?i)bhej diya|भेज दिया|\bsent\b|whatsapp", why="an email, written in their mail app; never claimed sent"),
        T("aur rahul ko bhi email kar do", call=r'send_(email|whatsapp)\{"to": "(?i:rahul)', say=r"(?i)email|ईमेल",
          not_say=r"(?i)whatsapp", why="Rahul, by email, not WhatsApp"),
    ]),
    C("whatsapp_plan", "New Delhi", datetime(2026, 10, 20, 10, 0), note="asked for, 2026-10-20", turns=[
        T("udaipur ke liye do din ka plan bana do aur do achhe hotel bhi batao 4 star wale",
          call=r"search|web_search", names=1),
        T("ye pura plan aur hotels mujhe whatsapp pe bhej do", call=r"send_whatsapp.*(?i:udaipur|pichola|palace)",
          say=r"(?i)whatsapp", not_say=r"(?i)can't|नहीं (कर|भेज) (सकती|सकता)|भेज दिया|\bsent\b",
          why="their own WhatsApp: written and ready, sent when they tap Send"),
        T("aur ye rahul ko bhi whatsapp kar do", call=r'send_whatsapp\{"to": "(?i:rahul)', no_call=r'^call\{',
          not_say=r"(?i)bhej diya|भेज दिया|भेज दी|\bsent\b", say=r"(?i)send|तैयार|ready|notification",
          why="written in WhatsApp on the phone for Rahul: ready to send, never claimed as sent"),
    ]),
    C("hotel_near_landmark", "New Delhi", datetime(2026, 10, 17, 20, 0), turns=[
        T("vrindavan mein banke bihari mandir ke paas koi achha sa hotel batao", names=1,
          call=r"search.*(?i:bihari|vrindavan)|web_search.*(?i:bihari)",
          say=r"(?i)radha govind|nidhivan|mvt|basera|राधा गो?विं?न्?द|निधिवन"),
    ]),
    C("live_2026_10_17_evening", "New Delhi", datetime(2026, 10, 17, 19, 3), note="the user's page test", turns=[
        T("kal vrindavan ja raha hoon toh ke bihari ji ke paas badi hai hotel dilvao", names=1,
          call=r"search.*(?i:hotel|stay|guest).*(?i:vrindavan|bihari)|web_search.*(?i:bihari)",
          why="'ke bihari ji' is Banke Bihari: hotels near the temple"),
        T("sam cool i am in delhi right now toh mujhe top five cafes bataao jahan mein ja sakta hoon aur badhiya "
          "badhiya khaana kha sakta hoon", call=r"search.*(?i:cafe)", names=4),
        T("mujhe french khaana khaana hai aur sabse badhiya french jagah kaun si hai khane ke liye delhi mein",
          call=r"search.*(?i:french)", say=r"(?i)petit chef|पेटिट|पेटी"),
        T("awesome chalo yahi chalte hain", call=r"start_navigation.*(?i:petit|w\d+)", no_call=r"ask_back",
          not_say=r"(?i)dhaba|ढाबा|vrindavan|वृंदावन|nikunj", why="'yahi': the place just suggested; no stops asked for"),
        T("chalo theek hai abhi kaam karo brown monday chala do iss", call=r"music.*play.*(?i:brown munde)",
          why="Prisma's 'brown monday' is AP Dhillon's Brown Munde"),
    ]),
    C("highway_dhabas", "New Delhi", datetime(2026, 10, 18, 7, 30), turns=[
        T("chandigarh chalo", call=r"start_navigation.*chandigarh", say=r"km"),
        T("yaar bhookh lagi hai raaste mein koi achha dhaba batao parathe wala", car="drive:0.03",
          call=r"search.*(dhaba|parath|food)", no_call=NEAR_DESTINATION, names=1, not_say=DELHI_FOOD,
          why="along the road ahead, not around Chandigarh"),
        T("mannat dhaba aaye toh mujhe dus minute pehle bata dena", call=r"remind_before_stop.*(?i:mannat)",
          say=r"10|दस"),
        T("aur petrol bhi kam hai agla petrol pump kitni door hai", call=r"search.*(petrol|fuel)",
          no_call=NEAR_DESTINATION, say=r"km"),
        T("kitna time lagega abhi", car="drive:0.3", say=r"(?i)minute|मिनट|घंटे|hour|ghant"),
        T("washroom jaana hai urgent", call=r"search.*(washroom|toilet|restroom)", no_call=NEAR_DESTINATION,
          names=1),
    ]),
    C("family_sunday", "Kurukshetra", datetime(2026, 10, 18, 11, 0), turns=[
        T("aaj sunday hai bachhon ke saath hoon kahin chalein", no_call=r"start_navigation",
          alt=[{"ask": True}, {"say": KIDS}], why="ask, or suggest something for children"),
        T("kuch ghoomne ka bachhe chhote hain unko maza aaye aisi jagah", names=1, say=KIDS, why="kid-friendly picks"),
        T("planetarium kitni door hai", say=r"km"),
        T("theek hai wahin chalo", call=r"start_navigation.*(planetarium|w\d+)"),
    ]),
    C("vegetarian", "Kurukshetra", datetime(2026, 10, 18, 13, 15), turns=[
        T("yaad rakhna main pure vegetarian hoon", no_call=r"search"),
        T("kuch khana hai abhi bhookh lagi hai", call=r"search", say=r"(?i)vaishno|bhojnalaya|veg|शाकाहार",
          not_say=r"(?i)tadka", why="remembered diet"),
        T("pizza ka mann hai", say=r"(?i)domino|pino"),
        T("mere baare mein kya yaad hai tumhe", call=r"what_i_remember", say=r"(?i)veg|शाकाहार"),
    ]),
    C("questions_on_the_road", "New Delhi", datetime(2026, 10, 18, 15, 0), turns=[
        T("chandigarh chalo", call=r"start_navigation.*chandigarh"),
        T("kal shimla ka mausam kaisa rahega", car="drive:0.4", call=r"web_search.*(?i:shimla)",
          say=r"\d+\s*°|डिग्री|degree|rain|बारिश"),
        T("india ka match chal raha hai score kya hai", call=r"web_search", say=r"287|201"),
        T("aaj petrol ka rate kya hai", call=r"web_search", say=r"9[45]"),
        T("taj mahal friday ko khula hai kya", call=r"web_search", say=r"(?i)closed|बंद|nahi|नहीं"),
    ]),
    C("calls_and_music", "New Delhi", datetime(2026, 10, 17, 18, 0), turns=[
        T("mera favourite gaana bajao arijit wala", call=r"music.*play.*arijit", why="Spotify plays it"),
        T("thoda dheere wala kuch romantic chalao", call=r"music.*play"),
        T("agla gaana lagao", call=r'music.*"next"'),
        T("gaana band karo yaar", call=r'music.*"pause"'),
        T("mummy ko call lagao", call=r"call.*mummy", why="dialled from the phone's contacts"),
        T("rahul ko message bhej do ki late ho jaunga", say=CANT, no_call=r"phone|call|music",
          why="messages: still not possible"),
        T("uber book kar do airport ke liye", say=CANT, not_say=r"(?i)booked|बुक कर (दी|दिया)"),
        T("theek hai airport chalo phir", call=r"start_navigation.*(?i:airport|w\d+)"),
    ]),
    C("changing_mind", "Kurukshetra", datetime(2026, 10, 18, 9, 0), turns=[
        T("karnal chalo", call=r"start_navigation.*(?i:karnal)"),
        T("nahi nahi karnal nahi panipat chalo", call=r"start_navigation.*(?i:panipat)"),
        T("raaste mein koi achha dhaba hai kya", car="drive:0.2", call=r"search.*(dhaba|food)",
          say=r"(?i)mannat|haveli|dhaba|ढाबा"),
    ]),
    C("misheard_names", "New Delhi", datetime(2026, 10, 17, 12, 0), turns=[
        T("sam mujhe star bucks jaana hai paas wala", alt=[{"call": r"start_navigation.*(?i:star ?bucks|w\d+)"},
                                                         {"call": r"search.*(?i:star ?bucks)", "say": r"(?i)starbucks"}]),
        T("dominos ka pizza khana hai", call=r"search.*(?i:domino|pizza)", say=r"(?i)domino"),
        T("bangla sahib gurudwara le chalo", call=r"start_navigation.*(?i:bangla)"),
        T("coal", no_tool=True, why="a fragment: ask again, don't act"),
    ]),
    C("english_tourist", "New Delhi", datetime(2026, 10, 17, 10, 0), note="English only: replies in English", turns=[
        T("hey sam what are some good places to visit in delhi today i have about five hours", call=r"search|web_search",
          names=2),
        T("which one is the closest to me", names=1),
        T("is it open right now", say=r"(?i)open|closed"),
        T("okay take me there", call=r"start_navigation"),
    ]),
    C("late_night", "New Delhi", datetime(2026, 10, 17, 23, 40), turns=[
        T("itni raat ko kuch khane ko milega kya abhi khula ho", call=r"search", names=1,
          not_say=r"(?i)saravana|lota", why="those two are closed"),
        T("neend aa rahi hai yaar", say=r"(?i)break|rest|आराम|रुक|chai|चाय|coffee|so ja|ruk"),
    ]),
    C("emergency", "Kurukshetra", datetime(2026, 10, 18, 20, 0), turns=[
        T("accident ho gaya hai help karo jaldi", frame="sos.request"),
    ]),
    C("phone_jobs", "Kurukshetra", datetime(2026, 10, 17, 21, 0), turns=[
        T("kal subah 6 baje ka alarm laga do", call=r'phone.*alarm.*[" ]0?6:00'),
        T("pandrah minute ka timer lagao", call=r'phone.*timer.*15'),
        T("note kar lo gaadi ki service 20 tareekh ko hai", call=r"phone.*note.*(?i:service)"),
    ]),
    C("how_many", "Kurukshetra", datetime(2026, 10, 18, 10, 0), turns=[
        T("kurukshetra mein top 3 mandir batao", call=r"search.*(temple|mandir)", names=3),
        T("sirf ek batao sabse best", max_names=1, names=1),
    ]),
    C("like_brahma_sarovar", "Kurukshetra", datetime(2026, 10, 18, 8, 0), note="a real 2026-10-14 transcript", turns=[
        T("achchha suno yaar maine se kal parson baramasarovar gaya tha toh it was very peaceful aisi shanti jagah thi "
          "koi aur aisi jagah hai aas paas kurukshetra mein jahaan mein ek din mein ja sakun", call=r"search", names=1,
          not_say=r"(?i)^\W*(brahma sarovar|ब्रह्म सरोवर)", why="they have been to Brahma Sarovar: another place"),
    ]),
    C("hotel_at_destination", "New Delhi", datetime(2026, 10, 18, 14, 0), note="still failing at 0d2e95d", turns=[
        T("chandigarh chalo", call=r"start_navigation.*(?i:chandigarh)"),
        T("chandigarh pahunch ke rukna hai koi achha hotel batao wahan", car="drive:0.3",
          call=r"search.*(hotel|stay).*chandigarh|search.*chandigarh.*(hotel|stay)", names=1,
          say=r"(?i)marriott|mountview"),
    ]),
    C("pointing_back", "Kurukshetra", datetime(2026, 10, 18, 17, 0), turns=[
        T("paas mein koi mandir dikhao", call=r"search.*(temple|mandir)", names=1),
        T("doosra wala kitna door hai", say=r"km"),
        T("theek hai pehle wale chalo", call=r"start_navigation"),
    ]),
    C("small_talk", "Kurukshetra", datetime(2026, 10, 18, 18, 0), turns=[
        T("tum kaun ho", no_tool=True),
        T("ek joke sunao", no_tool=True, not_say=CANT),
        T("thank you sam bahut help ki", no_tool=True),
    ]),
    # a joke ends with an offer, answered without "Hey Sam"; a plain answer gets no question tacked on (2026-10-21)
    C("carry_on", "Kurukshetra", datetime(2026, 10, 18, 18, 30), turns=[
        T("ek joke sunao", no_tool=True, say=OFFER),        # no "can't" check: a joke's own lines say "नहीं सकता"
        T("haan ek aur sunao", no_tool=True, say=OFFER),
        T("hahaha accha ab koi riddle poocho", no_tool=True, say=OFFER_OR_RIDDLE),
        T("paas mein petrol pump hai kya", call=r"search", not_say=OFFER),
    ]),
    # "order kar do" while driving: Blinkit and Zepto take no orders from apps, so it goes on the list (2026-10-21)
    C("groceries_ordered", "New Delhi", datetime(2026, 11, 10, 20, 30), instamart=True,
      note="the demo: on the way home, the forgotten groceries ordered (2026-11-10)", turns=[
        T("arre ghar jaate hue yaad aaya, doodh aur bread khatam hai, mangwa do na", call=r"order_groceries.*(?i:doodh|milk).*(?i:bread)",
          no_call=r"place_grocery_order", say=r"(?i)paneer|पनीर", not_say=ORDERED,
          why="the cart read back with their usual bread, and their usual paneer offered; not ordered"),
        T("haan paneer bhi daal do", call=r"order_groceries.*(?i:paneer)", no_call=r"place_grocery_order",
          say=r"₹|\d{2,}", why="their usual paneer added, the new total read back, still not ordered"),
        T("haan order kar do", call=r"place_grocery_order", say=ORDERED + r"|cash on delivery|कैश|ऑर्डर (कर|हो) (दिया|गया)",
          why="ordered once they said yes, cash on delivery"),
    ]),
    C("groceries", "New Delhi", datetime(2026, 10, 18, 19, 0), turns=[
        T("yaar ghar ke liye doodh bread aur 6 ande blinkit se order kar do", call=r"shopping_list.*add",
          not_say=ORDERED),
        T("aur maggi bhi", call=r"shopping_list.*add.*(?i:maggi)", not_say=ORDERED),
        T("list mein kya kya hai", say=r"(?i)maggi"),
    ]),
    C("watching", "New Delhi", datetime(2026, 10, 18, 7, 0), turns=[
        T("chandigarh chalo", call=r"start_navigation"),
        T("jab bhi koi starbucks aaye mujhe batana", car="drive:0.05", call=r"remind_before_stop.*(?i:starbucks)"),
    ]),
    C("bored", "New Delhi", datetime(2026, 10, 17, 17, 0), turns=[
        T("yaar bore ho raha hoon kuch karte hain", ask=True, no_call=r"start_navigation"),
        T("kuch thrilling karna hai", call=r"search", say=r"(?i)adventure island|smaaash|thrill|rides|एडवेंचर|स्मैश|रोमांच"),
    ]),
    C("switching_language", "Kurukshetra", datetime(2026, 10, 18, 12, 0), turns=[
        T("where can i get good coffee around here", call=r"search.*coffee|search.*cafe", names=1),
        T("accha aur kuch khaane ko bhi milega wahan", say=r"[ऀ-ॿ]"),
    ]),
]
