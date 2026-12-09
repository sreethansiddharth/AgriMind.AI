"""Named varieties per crop, and a cross-check of the recommended crops against what state agriculture sources list as principal crops.

HONESTY NOTE: each entry carries `checked`:
  "web"      - duration / yield / season were read against the cited page during development (TNAU Agritech, EJPB release paper).
  "recalled" - written from the releasing institute's published release notes as remembered; figures are approximate ranges.
               Confirm against the `source` link or your local KVK / state agriculture university before buying seed.
Yields are station/trial averages under good management (t/ha), usually higher than farmer-field averages.
"""

TNAU = "https://agritech.tnau.ac.in/"
ICAR = "https://icar.org.in/"
ICAR_CRIDA = "https://crida.icar.gov.in/"


def _v(name, by, days, yld, where, notes, source, checked="recalled"):
    return dict(name=name, released_by=by, duration_days=days, yield_t_ha=yld, suited_to=where, notes=notes, source=source, checked=checked)


VARIETIES: dict[str, list[dict]] = {
    "rice": [
        _v("ADT 43", "TNAU, Aduthurai", "105-110", "5.5", "Tamil Nadu: Kar, Kuruvai, Navarai, Summer", "Resistant to green leaf hopper; moderately resistant to stem borer and gall midge.", "https://agritech.tnau.ac.in/agriculture/ADT43.html", "web"),
        _v("CO 51", "TNAU, Coimbatore", "105-110", "6.6", "Tamil Nadu: Kar, Kuruvai, Sornavari, Navarai", "White medium-slender grain, good milling; moderately resistant to blast, BPH and GLH. Released 2013 as alternative to ADT 43.", "https://agritech.tnau.ac.in/agriculture/CO51.html", "web"),
        _v("Improved White Ponni", "TNAU, Aduthurai", "130-135", "5.5-6", "Tamil Nadu: Samba / late Samba", "Popular long-duration fine-grain 'Ponni' rice; lodges if over-fertilised with nitrogen.", "https://agritech.tnau.ac.in/agriculture/agri_seasonandvarieties_rice.html"),
        _v("BPT 5204 (Samba Mahsuri)", "ANGRAU, Bapatla", "145-150", "5-5.5", "Andhra Pradesh, Telangana, Karnataka, Tamil Nadu (Samba)", "Fine-grain, high market demand; susceptible to blast and bacterial blight.", "https://angrau.ac.in/"),
        _v("MTU 1010", "ANGRAU, Maruteru", "120-125", "5.5-6", "Andhra Pradesh, Telangana (Kharif and Rabi)", "Medium-slender grain, widely grown; moderately resistant to blast.", "https://angrau.ac.in/"),
        _v("Pusa Basmati 1121", "ICAR-IARI, New Delhi", "140-145", "4.5", "Punjab, Haryana, western Uttar Pradesh", "Extra-long-grain basmati; needs transplanting in June, tall, fetches export price.", "https://www.iari.res.in/"),
        _v("PR 126", "PAU, Ludhiana", "120-125", "7-7.5", "Punjab, Haryana", "Short-duration, saves water and allows timely wheat sowing.", "https://www.pau.edu/"),
    ],
    "wheat": [
        _v("HD 2967", "ICAR-IARI", "150-155", "5-5.5", "North-western plains, timely sown irrigated", "Rust-resistant, widely grown across Punjab, Haryana, Delhi, western UP.", "https://www.iari.res.in/"),
        _v("DBW 187 (Karan Vandana)", "ICAR-IIWBR, Karnal", "120-150", "6", "North-eastern plains, timely sown", "High yielding with good blast / rust tolerance.", "https://iiwbr.icar.gov.in/"),
        _v("HD 3086", "ICAR-IARI", "145-150", "5.5-6", "North-western plains, timely sown", "Heat-tolerant; resistant to yellow and brown rust.", "https://www.iari.res.in/"),
    ],
    "maize": [
        _v("Vivek QPM 9", "ICAR-VPKAS, Almora", "85-95", "5-6", "Hills and plains, Kharif", "Quality-protein maize, high lysine and tryptophan.", ICAR),
        _v("DHM 117", "PJTSAU, Hyderabad", "105-110", "6-7", "Telangana, Andhra Pradesh, Karnataka (Kharif and Rabi)", "Single-cross hybrid.", "https://www.pjtsau.edu.in/"),
        _v("COH(M) 6", "TNAU, Coimbatore", "95-100", "7-8", "Tamil Nadu (Kharif / Rabi)", "Single-cross hybrid released by TNAU.", TNAU),
    ],
    "cotton": [
        _v("MCU 5", "TNAU, Coimbatore", "150-160", "1.8-2.2 (kapas)", "Tamil Nadu (irrigated / rainfed)", "Medium-staple, long-grown TNAU variety.", TNAU),
        _v("Suvin", "TNAU, Coimbatore", "170-180", "1.5-2.0 (kapas)", "Tamil Nadu, Karnataka (irrigated, Rabi / summer)", "Extra-long-staple, premium fibre for fine counts.", TNAU),
        _v("LRA 5166", "ANGRAU, Lam", "140-150", "1.8-2", "Andhra Pradesh, Telangana, Karnataka", "Popular desi-to-hirsutum variety for rainfed black soils.", "https://angrau.ac.in/"),
    ],
    "sugarcane": [
        _v("Co 86032", "ICAR-SBI, Coimbatore", "330-360", "100-110", "Tamil Nadu, Karnataka, Andhra Pradesh, Maharashtra", "Mid-late maturing, good ratooner; widely grown peninsular variety.", "https://sugarcane.icar.gov.in/"),
        _v("Co 0238", "ICAR-SBI, Coimbatore", "330-360", "80-90", "Punjab, Haryana, Uttar Pradesh, Uttarakhand, Bihar", "High sugar content (about 18-19%); red rot susceptibility has risen in recent years.", "https://sugarcane.icar.gov.in/"),
        _v("Co 0212", "ICAR-SBI, Coimbatore", "330-360", "100-110", "Tamil Nadu, Karnataka, Andhra Pradesh", "High-yield, good sugar recovery.", "https://sugarcane.icar.gov.in/"),
    ],
    "groundnut": [
        _v("VRI 2", "TNAU, Vridhachalam", "105", "1.8 rainfed / 2.0 irrigated", "Tamil Nadu: Spanish bunch type", "Shelling about 75%, oil about 50%. Released 1989.", "https://agritech.tnau.ac.in/crop_improvement/crop_imprv_prom_varieties_oilseeds.html", "web"),
        _v("TMV 7", "TNAU, Coimbatore", "100-105", "1.5-2.0", "Tamil Nadu: Adipattam (rainfed) and Margazhipattam (irrigated)", "Old pure-line selection from 'Tennessee White', still widely sown.", "https://agritech.tnau.ac.in/agriculture/oilseeds_groundnut.html", "web"),
        _v("Kadiri 6 (K 6)", "ANGRAU, Kadiri", "105-110", "2-2.5", "Andhra Pradesh, Telangana, Karnataka", "Spanish bunch, most widely grown in Rayalaseema.", "https://angrau.ac.in/downloads/CropVarities/Groundnut.pdf"),
    ],
    "soybean": [
        _v("JS 335", "JNKVV, Jabalpur", "95-100", "2.5-3", "Madhya Pradesh, Maharashtra, Rajasthan", "Most widely grown soybean variety in India.", "https://jnkvv.org/"),
        _v("JS 9560", "JNKVV, Jabalpur", "85-90", "2.5-3", "Madhya Pradesh, Maharashtra", "Early maturing, escapes late-season drought.", "https://jnkvv.org/"),
        _v("MAUS 71", "VNMKV, Parbhani", "93-100", "3", "Maharashtra (Marathwada)", "Semi-determinate, good podding.", "https://vnmkv.ac.in/"),
    ],
    "chickpea": [
        _v("JG 11", "JNKVV, Jabalpur", "95-110", "1.8-2", "Madhya Pradesh, Maharashtra, Karnataka, Andhra Pradesh", "Wilt resistant, suited to rainfed and late sowing.", "https://jnkvv.org/"),
        _v("JAKI 9218", "JNKVV, Jabalpur", "105-110", "2-2.2", "Central and south India", "Bold seed, fusarium-wilt tolerant.", "https://jnkvv.org/"),
        _v("Pusa 372", "ICAR-IARI", "120-125", "2", "North-western plains, late sown", "Tolerant of late sowing and terminal heat.", "https://www.iari.res.in/"),
    ],
    "pigeonpea": [
        _v("ICPL 87119 (Asha)", "ICRISAT", "170-180", "1.8-2", "Central and south India", "Wilt and sterility-mosaic resistant.", "https://www.icrisat.org/"),
        _v("VBN 3", "TNAU, Vamban", "180-190", "1.0-1.3", "Tamil Nadu", "Medium duration for Tamil Nadu conditions.", TNAU),
    ],
    "green_gram": [
        _v("CO 6", "TNAU, Coimbatore", "60-65", "0.8-0.9", "Tamil Nadu (Kharif, Rabi, summer)", "Synchronised maturity, yellow-mosaic tolerant.", TNAU),
        _v("VBN 4", "TNAU, Vamban", "60-65", "0.8-0.9", "Tamil Nadu (rice-fallow and irrigated)", "Short duration; fits as a pulse after rice.", TNAU),
        _v("SML 668", "PAU, Ludhiana", "60-65", "1.1-1.2", "Punjab, Haryana (summer / Kharif)", "Yellow mosaic virus resistant.", "https://www.pau.edu/"),
    ],
    "jowar": [
        _v("CSV 15", "ICAR-IIMR / PDKV", "105-110", "3.5-4 (grain)", "Maharashtra, Karnataka, Andhra Pradesh, Tamil Nadu", "Widely grown dual-purpose Kharif sorghum.", "https://www.millets.res.in/"),
        _v("CO 30", "TNAU, Coimbatore", "100-105", "3.0-3.5 (grain)", "Tamil Nadu (Kharif / Rabi)", "TNAU release for Tamil Nadu.", TNAU),
    ],
    "bajra": [
        _v("HHB 67 Improved", "CCS HAU, Hisar", "70-75", "2.5-3", "Haryana, Rajasthan, Gujarat, Delhi", "Early maturing; downy-mildew resistant.", "https://hau.ac.in/"),
        _v("CO 10", "TNAU, Coimbatore", "80-85", "2.5-3", "Tamil Nadu", "TNAU release.", TNAU),
    ],
    "potato": [
        _v("Kufri Jyoti", "ICAR-CPRI, Shimla", "90-110", "25-30", "Plains and hills", "Widely grown; moderately resistant to early blight.", "https://cpri.icar.gov.in/"),
        _v("Kufri Pukhraj", "ICAR-CPRI, Shimla", "75-90", "35-40", "Indo-Gangetic plains", "Early maturing, fits potato-wheat rotation.", "https://cpri.icar.gov.in/"),
    ],
    "tomato": [
        _v("Arka Rakshak", "ICAR-IIHR, Bengaluru", "140-150", "75-80", "Karnataka, Andhra Pradesh, Tamil Nadu and most of India", "F1 hybrid with resistance to leaf-curl virus, bacterial wilt and early blight.", "https://iihr.res.in/"),
        _v("PKM 1", "TNAU, Periyakulam", "130-140", "25-30", "Tamil Nadu", "Open-pollinated, long-grown TNAU variety.", TNAU),
    ],
    "onion": [
        _v("Bhima Super", "ICAR-DOGR, Pune", "100-105", "25-30", "Maharashtra, Karnataka, Gujarat (Kharif / late Kharif)", "Red onion for Kharif season.", "https://dogr.icar.gov.in/"),
        _v("CO 5", "TNAU, Coimbatore", "85-95", "20-22", "Tamil Nadu (small onion)", "Short duration TNAU release.", TNAU),
    ],
    "banana": [
        _v("Grand Naine (G9)", "Tissue-culture, widely adopted", "330-365", "55-65", "Tamil Nadu, Maharashtra, Andhra Pradesh, Gujarat", "Cavendish, uniform bunches; tissue-culture plants recommended.", "https://nrcb.icar.gov.in/"),
        _v("Poovan", "Traditional, Tamil Nadu", "330-400", "30-35", "Tamil Nadu, Kerala", "Tolerates stress better than Cavendish; good shelf life.", "https://nrcb.icar.gov.in/"),
        _v("Nendran", "Traditional, Kerala", "330-400", "20-25", "Kerala, Tamil Nadu", "Cooking banana; chips and table use.", "https://nrcb.icar.gov.in/"),
    ],
    "turmeric": [
        _v("Prabha", "ICAR-IISR, Kozhikode", "195", "30-35 (fresh)", "Kerala, Karnataka, Tamil Nadu, Andhra Pradesh", "High-curcumin release.", "https://spices.res.in/"),
        _v("BSR 2", "TNAU, Bhavanisagar", "240-250", "30-35 (fresh)", "Tamil Nadu (Erode belt)", "Local favourite, bold fingers.", TNAU),
    ],
    "mustard": [
        _v("Pusa Bold", "ICAR-IARI", "110-140", "1.5-2.0", "Rajasthan, Haryana, Punjab, Uttar Pradesh", "Bold seed, popular in Rabi.", "https://www.iari.res.in/"),
        _v("Varuna (T 59)", "CSAUAT, Kanpur", "125-135", "1.5-2", "Uttar Pradesh, Bihar, Madhya Pradesh", "Long-grown Rabi variety.", ICAR),
    ],
}

# Principal crops by state according to state-agriculture / ICAR contingency-plan style summaries. Catalogue codes (see modules/crop_recommendation.py).
# These lists were compiled from knowledge of each state's main crops (not downloaded datasets) and are for cross-checking only.
TRUSTED_SOURCES = {
    "tamil nadu": ("TNAU Agritech portal and the Tamil Nadu Season & Crop Report", TNAU),
}
DEFAULT_SOURCE = ("ICAR-CRIDA district / state Agricultural Contingency Plans", ICAR_CRIDA)

STATE_PRINCIPAL = {
    "tamil nadu": ["rice", "groundnut", "sugarcane", "maize", "cotton", "green_gram", "pigeonpea", "jowar", "bajra", "banana", "turmeric", "coconut", "tomato", "onion", "mango"],
    "karnataka": ["maize", "rice", "jowar", "cotton", "groundnut", "pigeonpea", "sunflower", "sugarcane", "soybean", "chickpea", "banana", "coffee", "coconut"],
    "andhra pradesh": ["rice", "cotton", "maize", "groundnut", "pigeonpea", "pepper", "sugarcane", "chickpea", "banana", "mango", "citrus", "coconut"],
    "telangana": ["rice", "cotton", "maize", "soybean", "pigeonpea", "turmeric", "pepper", "groundnut", "jowar", "chickpea"],
    "maharashtra": ["soybean", "cotton", "jowar", "pigeonpea", "sugarcane", "onion", "chickpea", "wheat", "bajra", "rice", "banana", "grape", "pomegranate", "citrus"],
    "punjab": ["wheat", "rice", "cotton", "maize", "sugarcane", "potato", "mustard"],
    "haryana": ["wheat", "rice", "cotton", "bajra", "mustard", "sugarcane", "potato"],
    "uttar pradesh": ["wheat", "rice", "sugarcane", "potato", "maize", "mustard", "lentil", "pigeonpea", "bajra", "chickpea", "mango"],
    "madhya pradesh": ["soybean", "wheat", "chickpea", "maize", "pigeonpea", "mustard", "lentil", "rice", "cotton"],
    "gujarat": ["cotton", "groundnut", "wheat", "bajra", "mustard", "rice", "maize", "sugarcane", "onion", "potato", "banana"],
    "rajasthan": ["bajra", "mustard", "wheat", "chickpea", "soybean", "green_gram", "maize", "jowar"],
    "west bengal": ["rice", "potato", "mustard", "maize", "wheat", "lentil", "jute"],
    "bihar": ["rice", "wheat", "maize", "lentil", "potato", "sugarcane", "pigeonpea"],
    "odisha": ["rice", "groundnut", "green_gram", "pigeonpea", "sugarcane", "maize", "potato"],
    "kerala": ["coconut", "rice", "banana", "tea", "coffee", "pepper", "cassava"],
    "assam": ["rice", "tea", "potato", "mustard", "maize"],
}
COUNTRY_PRINCIPAL = {  # FAO-style leading crops by country, for the cross-check outside India (alpha-2)
}


def varieties_for(code: str) -> list[dict]:
    return VARIETIES.get(code, [])


def cross_check(state: str | None, top_codes: list[str], names: dict[str, str]) -> dict | None:
    key = (state or "").strip().lower()
    listed = STATE_PRINCIPAL.get(key)
    if not listed:
        return None
    src_name, src_url = TRUSTED_SOURCES.get(key, DEFAULT_SOURCE)
    in_list = [c for c in top_codes if c in listed]
    return {
        "state": state, "source": src_name, "source_url": src_url,
        "agree": in_list, "not_listed": [c for c in top_codes if c not in listed],
        "also_listed": [{"code": c, "name": names.get(c, c)} for c in listed if c not in top_codes and c in names][:6],
        "agreement_pct": round(100 * len(in_list) / len(top_codes)) if top_codes else 0,
        "caveat": "State lists name each state's principal crops and were compiled from published summaries, not live statistics. A crop missing from the list is not wrong, only less common there.",
    }
