"""Representative points for every Indian state and union territory.

Each state has 1-3 points: farming districts plus frost-prone hill stations. Points are
forecast locations for statewide frost statistics, not a full coverage of every district.
"""

from __future__ import annotations

# (state id, English name, Hindi name, kind: "state" | "ut", points [(place, lat, lon, setting)])
_STATES = [
    ("AP", "Andhra Pradesh", "आंध्र प्रदेश", "state", [("Anantapur", 14.68, 77.60, "farm"), ("Araku Valley", 18.33, 82.87, "hill")]),
    ("AR", "Arunachal Pradesh", "अरुणाचल प्रदेश", "state", [("Itanagar", 27.08, 93.61, "farm"), ("Tawang", 27.59, 91.86, "hill")]),
    ("AS", "Assam", "असम", "state", [("Guwahati", 26.14, 91.74, "farm"), ("Jorhat", 26.75, 94.20, "farm")]),
    ("BR", "Bihar", "बिहार", "state", [("Patna", 25.59, 85.14, "farm"), ("Gaya", 24.79, 85.00, "farm")]),
    ("CG", "Chhattisgarh", "छत्तीसगढ़", "state", [("Raipur", 21.25, 81.63, "farm"), ("Ambikapur", 23.12, 83.20, "farm")]),
    ("GA", "Goa", "गोवा", "state", [("Panaji", 15.49, 73.83, "farm")]),
    ("GJ", "Gujarat", "गुजरात", "state", [("Ahmedabad", 23.02, 72.57, "farm"), ("Palanpur", 24.17, 72.43, "farm")]),
    ("HR", "Haryana", "हरियाणा", "state", [("Hisar", 29.15, 75.72, "farm"), ("Karnal", 29.69, 76.99, "farm")]),
    ("HP", "Himachal Pradesh", "हिमाचल प्रदेश", "state", [("Mandi", 31.71, 76.93, "farm"), ("Shimla", 31.10, 77.17, "hill")]),
    ("JH", "Jharkhand", "झारखंड", "state", [("Ranchi", 23.34, 85.31, "farm")]),
    ("KA", "Karnataka", "कर्नाटक", "state", [("Bengaluru", 12.97, 77.59, "farm"), ("Chikkamagaluru", 13.32, 75.77, "hill")]),
    ("KL", "Kerala", "केरल", "state", [("Palakkad", 10.78, 76.65, "farm"), ("Munnar", 10.09, 77.06, "hill")]),
    ("MP", "Madhya Pradesh", "मध्य प्रदेश", "state", [("Gwalior", 26.22, 78.18, "farm"), ("Bhopal", 23.26, 77.41, "farm"), ("Pachmarhi", 22.47, 78.43, "hill")]),
    ("MH", "Maharashtra", "महाराष्ट्र", "state", [("Nashik", 19.99, 73.79, "farm"), ("Mahabaleshwar", 17.92, 73.66, "hill")]),
    ("MN", "Manipur", "मणिपुर", "state", [("Imphal", 24.82, 93.94, "farm")]),
    ("ML", "Meghalaya", "मेघालय", "state", [("Shillong", 25.58, 91.89, "hill")]),
    ("MZ", "Mizoram", "मिज़ोरम", "state", [("Aizawl", 23.73, 92.72, "hill")]),
    ("NL", "Nagaland", "नागालैंड", "state", [("Kohima", 25.67, 94.11, "hill")]),
    ("OD", "Odisha", "ओडिशा", "state", [("Bhubaneswar", 20.30, 85.82, "farm"), ("Koraput", 18.81, 82.71, "hill")]),
    ("PB", "Punjab", "पंजाब", "state", [("Bathinda", 30.21, 74.95, "farm"), ("Jalandhar", 31.33, 75.58, "farm"), ("Gurdaspur", 32.04, 75.40, "farm")]),
    ("RJ", "Rajasthan", "राजस्थान", "state", [("Sri Ganganagar", 29.90, 73.88, "farm"), ("Churu", 28.30, 74.95, "farm"), ("Mount Abu", 24.59, 72.71, "hill")]),
    ("SK", "Sikkim", "सिक्किम", "state", [("Gangtok", 27.33, 88.61, "hill")]),
    ("TN", "Tamil Nadu", "तमिलनाडु", "state", [("Coimbatore", 11.02, 76.96, "farm"), ("Ooty", 11.41, 76.70, "hill")]),
    ("TS", "Telangana", "तेलंगाना", "state", [("Hyderabad", 17.39, 78.49, "farm"), ("Adilabad", 19.67, 78.53, "farm")]),
    ("TR", "Tripura", "त्रिपुरा", "state", [("Agartala", 23.83, 91.28, "farm")]),
    ("UP", "Uttar Pradesh", "उत्तर प्रदेश", "state", [("Agra", 27.18, 78.01, "farm"), ("Bareilly", 28.37, 79.43, "farm"), ("Gorakhpur", 26.76, 83.37, "farm")]),
    ("UK", "Uttarakhand", "उत्तराखंड", "state", [("Pantnagar", 29.02, 79.49, "farm"), ("Dehradun", 30.32, 78.03, "farm")]),
    ("WB", "West Bengal", "पश्चिम बंगाल", "state", [("Kolkata", 22.57, 88.36, "farm"), ("Darjeeling", 27.04, 88.26, "hill")]),
    ("AN", "Andaman and Nicobar Islands", "अंडमान और निकोबार द्वीपसमूह", "ut", [("Port Blair", 11.62, 92.73, "farm")]),
    ("CH", "Chandigarh", "चंडीगढ़", "ut", [("Chandigarh", 30.73, 76.78, "farm")]),
    ("DN", "Dadra and Nagar Haveli and Daman and Diu", "दादरा और नगर हवेली और दमन और दीव", "ut", [("Silvassa", 20.27, 73.01, "farm")]),
    ("DL", "Delhi", "दिल्ली", "ut", [("New Delhi", 28.61, 77.21, "farm")]),
    ("JK", "Jammu and Kashmir", "जम्मू और कश्मीर", "ut", [("Jammu", 32.73, 74.86, "farm"), ("Srinagar", 34.08, 74.80, "hill")]),
    ("LA", "Ladakh", "लद्दाख", "ut", [("Leh", 34.15, 77.58, "hill")]),
    ("LD", "Lakshadweep", "लक्षद्वीप", "ut", [("Kavaratti", 10.57, 72.64, "farm")]),
    ("PY", "Puducherry", "पुडुचेरी", "ut", [("Puducherry", 11.94, 79.81, "farm")]),
]

STATES = [
    {"id": sid, "name": {"en": en, "hi": hi}, "kind": kind,
     "points": [{"place": p, "lat": lat, "lon": lon, "setting": setting} for p, lat, lon, setting in pts]}
    for sid, en, hi, kind, pts in _STATES
]
STATES_BY_ID = {s["id"]: s for s in STATES}

# Flat list of (state id, point) in a stable order.
POINTS = [(s["id"], p) for s in STATES for p in s["points"]]
