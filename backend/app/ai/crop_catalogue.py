"""One crop vocabulary across all data sources.

`production` = crop names in the district crop-production statistics (data.gov.in),
`kaggle` = label in the Kaggle Crop Recommendation dataset. A crop may be missing from a source.
"""

CROPS: dict[str, dict] = {
    "rice": {"name": "Rice (paddy)", "production": ["Rice", "Paddy"], "kaggle": "rice"},
    "wheat": {"name": "Wheat", "production": ["Wheat"]},
    "maize": {"name": "Maize", "production": ["Maize"], "kaggle": "maize"},
    "cotton": {"name": "Cotton", "production": ["Cotton(lint)"], "kaggle": "cotton"},
    "soybean": {"name": "Soybean", "production": ["Soyabean"]},
    "chickpea": {"name": "Chickpea (gram)", "production": ["Gram"], "kaggle": "chickpea"},
    "jowar": {"name": "Sorghum (jowar)", "production": ["Jowar"]},
    "bajra": {"name": "Pearl millet (bajra)", "production": ["Bajra"]},
    "sugarcane": {"name": "Sugarcane", "production": ["Sugarcane"]},
    "groundnut": {"name": "Groundnut", "production": ["Groundnut"]},
    "mustard": {"name": "Mustard / rapeseed", "production": ["Rapeseed &Mustard"]},
    "pigeonpea": {"name": "Pigeon pea (tur)", "production": ["Arhar/Tur"], "kaggle": "pigeonpeas"},
    "black_gram": {"name": "Black gram (urad)", "production": ["Urad"], "kaggle": "blackgram"},
    "green_gram": {"name": "Green gram (moong)", "production": ["Moong(Green Gram)"], "kaggle": "mungbean"},
    "lentil": {"name": "Lentil (masur)", "production": ["Masoor"], "kaggle": "lentil"},
    "sesame": {"name": "Sesame (til)", "production": ["Sesamum"]},
    "ragi": {"name": "Finger millet (ragi)", "production": ["Ragi"]},
    "sunflower": {"name": "Sunflower", "production": ["Sunflower"]},
    "potato": {"name": "Potato", "production": ["Potato"]},
    "onion": {"name": "Onion", "production": ["Onion"]},
    "chilli": {"name": "Chilli", "production": ["Dry chillies"]},
    "turmeric": {"name": "Turmeric", "production": ["Turmeric"]},
    "barley": {"name": "Barley", "production": ["Barley"]},
    "castor": {"name": "Castor", "production": ["Castor seed"]},
    "horse_gram": {"name": "Horse gram", "production": ["Horse-gram"]},
    "moth_bean": {"name": "Moth bean", "production": ["Moth"], "kaggle": "mothbeans"},
    "jute": {"name": "Jute", "production": ["Jute"], "kaggle": "jute"},
    "coconut": {"name": "Coconut", "production": ["Coconut"], "kaggle": "coconut"},
    "banana": {"name": "Banana", "production": ["Banana"], "kaggle": "banana"},
    "mango": {"name": "Mango", "production": ["Mango"], "kaggle": "mango"},
    "tomato": {"name": "Tomato", "production": ["Tomato"]},
    "kidney_bean": {"name": "Kidney bean (rajma)", "kaggle": "kidneybeans"},
    "pomegranate": {"name": "Pomegranate", "kaggle": "pomegranate"},
    "grapes": {"name": "Grapes", "kaggle": "grapes"},
    "watermelon": {"name": "Watermelon", "kaggle": "watermelon"},
    "muskmelon": {"name": "Muskmelon", "kaggle": "muskmelon"},
    "apple": {"name": "Apple", "kaggle": "apple"},
    "orange": {"name": "Orange", "kaggle": "orange"},
    "papaya": {"name": "Papaya", "kaggle": "papaya"},
    "coffee": {"name": "Coffee", "kaggle": "coffee"},
}

PRODUCTION_TO_CODE = {p: code for code, c in CROPS.items() for p in c.get("production", [])}
KAGGLE_TO_CODE = {c["kaggle"]: code for code, c in CROPS.items() if c.get("kaggle")}
