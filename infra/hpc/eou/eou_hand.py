# Hand-written training examples (kept apart from eou_set.py, the test set). 1 = finished, 0 = paused mid-thought.
UNFINISHED = """
koi achhi si | koi badhiya wala | woh jo | woh wali jagah | hum log | humein | main | main na | mera ek dost
kya aap | kya tum | kya hum log | kya ye | kya woh | sam mujhe | sam ek | sam kya | sam tum | hey sam ek minute
ek minute | ek second | ruko ek | suno na | suno sam | achha sam | dekho | dekho yaar | yaar sam | bhai sam
agar hum | agar raaste mein | jab tak | jab hum pahunchenge | pehle | pehle hum | baad mein | uske baad | phir hum
mujhe lagta hai | mujhe nahi pata | main soch rahi thi | hum soch rahe the | idea ye hai | plan ye hai | baat ye hai
kal subah | aaj shaam | parson | agle hafte | weekend pe | raat ko | dopahar mein khaane ke liye koi | thoda sa
koi aisi | koi aisa | kuch aisa | kuch achha sa | kuch halka | do teen | ek do | teen chaar log | sabse achha
jaipur ke raaste mein koi | highway pe koi | mall ke paas wala | station ke saamne | uske paas | wahan pe
basically | actually | honestly | the thing is | what i want is | i need | can we | could you | is there any
let me | so | well | umm | uh | hmm toh | toh basically | matlab ye ki | jaise ki
mujhe chahiye | humein chahiye | ek aisi jagah | ek aisa dhaba | ek achha sa cafe | do log ke liye | bachon ke liye
mummy ke liye kuch | papa ko | priya ka | rahul ki | dost ki shaadi | birthday ke liye | anniversary pe
petrol bhi | aur ek | ek aur | ek aur cheez | aur haan ek | aur woh | aur sam | lekin sam | but sam
jo pichli baar | jo kal | jaisa ki | jitna jaldi | jitni door | kitne baje tak | kis taraf | kaun sa
sunset ke time | subah subah | khaane mein | peene ko | dekhne ke liye | ghoomne ke liye | rukne ke liye
""".replace("\n", " ").split("|")
FINISHED = """
nahi | ok sam | theek hai | thik hai chalo | achha | shukriya | thanks yaar | bas | ho gaya | samajh gaya
chalo | chalte hain | ruko | ruk jao | aage chalo | wapas chalo | ghar chalo | office chalo | yahin ruko
kahan hai | kitni door hai | kab tak | kaun sa | kya hua | kaise | kyun | sach mein | pakka | wah
shimla mein kya dekhein | manali mein kahan rukein | delhi mein kahan khaayein | raaste mein kya hai
humein shimla jaana hai | mujhe ghar pahunchna hai | hum late ho rahe hain | traffic bahut hai yahan
mujhe chai chahiye | humein paani chahiye | ek coffee mil jaaye | thoda ruk jaate hain | break le lete hain
kal subah jaldi nikalna hai | aaj raat yahin rukenge | parson wapas aayenge | weekend pe phir aayenge
mujhe nahi pata | pata nahi | koi baat nahi | chhodo | rehne do | jaane do | sab theek hai
gaana chala do | ac kam karo | window band karo | volume badhao | kuch bolo | joke sunao | kahani sunao
priya ka birthday kal hai | rahul ki shaadi agle mahine hai | mummy ko call karna hai | papa ghar pe hain
kitne baje pahunchenge | aur kitna time lagega | toll kitna hai | petrol kitna bacha hai | battery kitni hai
koi baat nahi chalo | theek hai wahi chalo | haan wahi add karo | nahi dusra wala | pehle wala better hai
yahan ka famous kya hai | is shehar mein kya mashhoor hai | ye jagah kis liye famous hai
what time is it | how far is it | where are we | is it open | that sounds good | let's go there | no thanks
i'm hungry | i need a break | we are almost there | take the next exit | skip this one | that's all
mujhe kuch meetha khaana hai | koi achha sa cafe batao | ek achha dhaba dikhao | hum do log hain
bachon ke liye kuch khaane ko chahiye | mummy ke liye dawai leni hai | papa ko station chhodna hai
mujhe neend aa rahi hai yaar | gaadi garam ho rahi hai | tyre mein hawa kam hai | aage accident hua hai
jaipur ke raaste mein dhaba batao | highway pe petrol pump dikhao | mall ke paas parking hai kya
""".replace("\n", " ").split("|")
H = [(x.strip(), 0) for x in UNFINISHED if x.strip()] + [(x.strip(), 1) for x in FINISHED if x.strip()]
