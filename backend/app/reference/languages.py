"""Languages offered for machine translation: (code, English name, name in the language itself)."""

_LANGUAGES = """
en|English|English
af|Afrikaans|Afrikaans
ak|Akan (Twi)|Twi
am|Amharic|አማርኛ
ar|Arabic|العربية
as|Assamese|অসমীয়া
ay|Aymara|Aymar aru
az|Azerbaijani|Azərbaycanca
ba|Bashkir|Башҡортса
be|Belarusian|Беларуская
bg|Bulgarian|Български
bho|Bhojpuri|भोजपुरी
bm|Bambara|Bamanankan
bn|Bengali|বাংলা
bo|Tibetan|བོད་སྐད་
br|Breton|Brezhoneg
bs|Bosnian|Bosanski
ca|Catalan|Català
ceb|Cebuano|Cebuano
ckb|Kurdish (Sorani)|کوردیی ناوەندی
co|Corsican|Corsu
cs|Czech|Čeština
cy|Welsh|Cymraeg
da|Danish|Dansk
de|German|Deutsch
doi|Dogri|डोगरी
dv|Dhivehi|ދިވެހި
dz|Dzongkha|རྫོང་ཁ
ee|Ewe|Eʋegbe
el|Greek|Ελληνικά
eo|Esperanto|Esperanto
es|Spanish|Español
et|Estonian|Eesti
eu|Basque|Euskara
fa|Persian|فارسی
fi|Finnish|Suomi
fil|Filipino|Filipino
fj|Fijian|Vosa Vakaviti
fo|Faroese|Føroyskt
fr|French|Français
fy|Frisian|Frysk
ga|Irish|Gaeilge
gd|Scottish Gaelic|Gàidhlig
gl|Galician|Galego
gn|Guarani|Avañeʼẽ
gom|Konkani|कोंकणी
gu|Gujarati|ગુજરાતી
ha|Hausa|Hausa
haw|Hawaiian|ʻŌlelo Hawaiʻi
he|Hebrew|עברית
hi|Hindi|हिन्दी
hmn|Hmong|Hmoob
hr|Croatian|Hrvatski
ht|Haitian Creole|Kreyòl ayisyen
hu|Hungarian|Magyar
hy|Armenian|Հայերեն
id|Indonesian|Bahasa Indonesia
ig|Igbo|Igbo
ilo|Ilocano|Ilokano
is|Icelandic|Íslenska
it|Italian|Italiano
ja|Japanese|日本語
jv|Javanese|Basa Jawa
ka|Georgian|ქართული
kk|Kazakh|Қазақша
km|Khmer|ខ្មែរ
kn|Kannada|ಕನ್ನಡ
ko|Korean|한국어
kri|Krio|Krio
ks|Kashmiri|کٲشُر
ku|Kurdish (Kurmanji)|Kurdî
ky|Kyrgyz|Кыргызча
la|Latin|Latina
lb|Luxembourgish|Lëtzebuergesch
lg|Luganda|Luganda
ln|Lingala|Lingála
lo|Lao|ລາວ
lt|Lithuanian|Lietuvių
lus|Mizo|Mizo ṭawng
lv|Latvian|Latviešu
mai|Maithili|मैथिली
mg|Malagasy|Malagasy
mi|Maori|Te reo Māori
mk|Macedonian|Македонски
ml|Malayalam|മലയാളം
mn|Mongolian|Монгол
mni|Manipuri (Meitei)|ꯃꯩꯇꯩ ꯂꯣꯟ
mr|Marathi|मराठी
ms|Malay|Bahasa Melayu
mt|Maltese|Malti
my|Burmese|မြန်မာ
ne|Nepali|नेपाली
nl|Dutch|Nederlands
no|Norwegian|Norsk
nso|Sepedi|Sepedi
ny|Chichewa|Chichewa
oc|Occitan|Occitan
om|Oromo|Afaan Oromoo
or|Odia|ଓଡ଼ିଆ
pa|Punjabi|ਪੰਜਾਬੀ
pl|Polish|Polski
ps|Pashto|پښتو
pt|Portuguese|Português
qu|Quechua|Runasimi
rm|Romansh|Rumantsch
rn|Kirundi|Ikirundi
ro|Romanian|Română
ru|Russian|Русский
rw|Kinyarwanda|Ikinyarwanda
sa|Sanskrit|संस्कृतम्
sat|Santali|ᱥᱟᱱᱛᱟᱲᱤ
sd|Sindhi|سنڌي
si|Sinhala|සිංහල
sk|Slovak|Slovenčina
sl|Slovenian|Slovenščina
sm|Samoan|Gagana Samoa
sn|Shona|chiShona
so|Somali|Soomaali
sq|Albanian|Shqip
sr|Serbian|Српски
ss|Swati|siSwati
st|Sesotho|Sesotho
su|Sundanese|Basa Sunda
sv|Swedish|Svenska
sw|Swahili|Kiswahili
ta|Tamil|தமிழ்
te|Telugu|తెలుగు
tg|Tajik|Тоҷикӣ
th|Thai|ไทย
ti|Tigrinya|ትግርኛ
tk|Turkmen|Türkmençe
tn|Setswana|Setswana
to|Tongan|Lea fakatonga
tr|Turkish|Türkçe
ts|Tsonga|Xitsonga
tt|Tatar|Татарча
ug|Uyghur|ئۇيغۇرچە
uk|Ukrainian|Українська
ur|Urdu|اردو
uz|Uzbek|Oʻzbekcha
vi|Vietnamese|Tiếng Việt
wo|Wolof|Wolof
xh|Xhosa|isiXhosa
yi|Yiddish|ייִדיש
yo|Yoruba|Yorùbá
zh|Chinese (Simplified)|简体中文
zh-TW|Chinese (Traditional)|繁體中文
zu|Zulu|isiZulu
"""

RTL = {"ar", "ckb", "dv", "fa", "he", "ks", "ps", "sd", "ug", "ur", "yi"}

LANGUAGES = [dict(zip(("code", "name", "native"), line.split("|")), rtl=line.split("|")[0] in RTL)
             for line in _LANGUAGES.strip().splitlines()]
BY_CODE = {x["code"]: x for x in LANGUAGES}
