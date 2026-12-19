"""Areas and demo farmers.

Each area is a district centre point in a potato or mustard belt, used as the
forecast location. Farmers are SIMULATED demo records, not real people.
"""

AREAS = [
    {"id": "jalandhar", "state": "Punjab", "crop": "potato", "lat": 31.326, "lon": 75.576,
     "name": {"en": "Jalandhar", "hi": "जालंधर", "pa": "ਜਲੰਧਰ"}},
    {"id": "hoshiarpur", "state": "Punjab", "crop": "potato", "lat": 31.532, "lon": 75.911,
     "name": {"en": "Hoshiarpur", "hi": "होशियारपुर", "pa": "ਹੁਸ਼ਿਆਰਪੁਰ"}},
    {"id": "kapurthala", "state": "Punjab", "crop": "potato", "lat": 31.380, "lon": 75.381,
     "name": {"en": "Kapurthala", "hi": "कपूरथला", "pa": "ਕਪੂਰਥਲਾ"}},
    {"id": "ludhiana", "state": "Punjab", "crop": "mustard", "lat": 30.901, "lon": 75.857,
     "name": {"en": "Ludhiana", "hi": "लुधियाना", "pa": "ਲੁਧਿਆਣਾ"}},
    {"id": "hisar", "state": "Haryana", "crop": "mustard", "lat": 29.149, "lon": 75.722,
     "name": {"en": "Hisar", "hi": "हिसार", "pa": "ਹਿਸਾਰ"}},
    {"id": "bharatpur", "state": "Rajasthan", "crop": "mustard", "lat": 27.217, "lon": 77.490,
     "name": {"en": "Bharatpur", "hi": "भरतपुर", "pa": "ਭਰਤਪੁਰ"}},
    {"id": "agra", "state": "Uttar Pradesh", "crop": "potato", "lat": 27.177, "lon": 78.008,
     "name": {"en": "Agra", "hi": "आगरा", "pa": "ਆਗਰਾ"}},
    {"id": "farrukhabad", "state": "Uttar Pradesh", "crop": "potato", "lat": 27.390, "lon": 79.580,
     "name": {"en": "Farrukhabad", "hi": "फ़र्रुख़ाबाद", "pa": "ਫ਼ੱਰੁਖ਼ਾਬਾਦ"}},
    {"id": "kannauj", "state": "Uttar Pradesh", "crop": "potato", "lat": 27.055, "lon": 79.920,
     "name": {"en": "Kannauj", "hi": "कन्नौज", "pa": "ਕੰਨੌਜ"}},
]

AREAS_BY_ID = {a["id"]: a for a in AREAS}

# SIMULATED demo farmers. `lang` is the language of their alert text.
FARMERS = [
    {"id": "f-gurpreet", "name": "Gurpreet Singh", "area": "jalandhar", "lang": "pa", "simulated": True},
    {"id": "f-harjit", "name": "Harjit Kaur", "area": "hoshiarpur", "lang": "pa", "simulated": True},
    {"id": "f-balwinder", "name": "Balwinder Singh", "area": "kapurthala", "lang": "pa", "simulated": True},
    {"id": "f-manjeet", "name": "Manjeet Kaur", "area": "ludhiana", "lang": "pa", "simulated": True},
    {"id": "f-sunil", "name": "Sunil Kumar", "area": "hisar", "lang": "hi", "simulated": True},
    {"id": "f-rajesh", "name": "Rajesh Meena", "area": "bharatpur", "lang": "hi", "simulated": True},
    {"id": "f-ramesh", "name": "Ramesh Yadav", "area": "agra", "lang": "hi", "simulated": True},
    {"id": "f-savitri", "name": "Savitri Devi", "area": "farrukhabad", "lang": "hi", "simulated": True},
    {"id": "f-anil", "name": "Anil Rajput", "area": "kannauj", "lang": "hi", "simulated": True},
]

FARMERS_BY_ID = {f["id"]: f for f in FARMERS}
