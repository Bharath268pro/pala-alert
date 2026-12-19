"""Fixed alert templates in Hindi, Punjabi and English.

Alert text never goes through a language model: the numbers and the advice
come straight from the rules engine. Punjabi wording should be checked by a
native speaker before real use.
"""

from __future__ import annotations

from pala.frost import HIGH, LOW, MODERATE, NO_DATA, Assessment

LANGS = ("hi", "pa", "en")

_PERIODS = {
    "hi": [(4, "सुबह"), (12, "दोपहर"), (16, "शाम"), (20, "रात")],
    "pa": [(4, "ਸਵੇਰੇ"), (12, "ਦੁਪਹਿਰ"), (16, "ਸ਼ਾਮ"), (20, "ਰਾਤ")],
}
_OCLOCK = {"hi": "बजे", "pa": "ਵਜੇ"}

TEMPLATES = {
    "hi": {
        HIGH: (
            "पाला चेतावनी: आज रात {area} में पाले का ख़तरा ज़्यादा है। "
            "न्यूनतम तापमान लगभग {min_temp} डिग्री, {min_time} के आसपास। "
            "फ़सल बचाने के लिए {irrigate_by} से पहले हल्की सिंचाई करें।"
        ),
        MODERATE: (
            "पाला सावधानी: आज रात {area} में पाला पड़ने की संभावना है। "
            "न्यूनतम तापमान लगभग {min_temp} डिग्री, {min_time} के आसपास। "
            "खेत पर नज़र रखें और हो सके तो {irrigate_by} से पहले हल्की सिंचाई करें।"
        ),
        LOW: "आज रात {area} में पाले का ख़तरा कम है। न्यूनतम तापमान लगभग {min_temp} डिग्री।",
        NO_DATA: "आज रात {area} के लिए ताज़ा मौसम आंकड़े उपलब्ध नहीं हैं, इसलिए अभी कोई सलाह नहीं दी जा रही।",
    },
    "pa": {
        HIGH: (
            "ਕੋਰਾ ਚੇਤਾਵਨੀ: ਅੱਜ ਰਾਤ {area} ਵਿੱਚ ਕੋਰੇ ਦਾ ਖ਼ਤਰਾ ਵੱਧ ਹੈ। "
            "ਘੱਟੋ-ਘੱਟ ਤਾਪਮਾਨ ਲਗਭਗ {min_temp} ਡਿਗਰੀ, {min_time} ਦੇ ਨੇੜੇ। "
            "ਫ਼ਸਲ ਬਚਾਉਣ ਲਈ {irrigate_by} ਤੋਂ ਪਹਿਲਾਂ ਹਲਕੀ ਸਿੰਚਾਈ ਕਰੋ।"
        ),
        MODERATE: (
            "ਕੋਰਾ ਸਾਵਧਾਨੀ: ਅੱਜ ਰਾਤ {area} ਵਿੱਚ ਕੋਰਾ ਪੈਣ ਦੀ ਸੰਭਾਵਨਾ ਹੈ। "
            "ਘੱਟੋ-ਘੱਟ ਤਾਪਮਾਨ ਲਗਭਗ {min_temp} ਡਿਗਰੀ, {min_time} ਦੇ ਨੇੜੇ। "
            "ਖੇਤ ਦਾ ਧਿਆਨ ਰੱਖੋ ਅਤੇ ਹੋ ਸਕੇ ਤਾਂ {irrigate_by} ਤੋਂ ਪਹਿਲਾਂ ਹਲਕੀ ਸਿੰਚਾਈ ਕਰੋ।"
        ),
        LOW: "ਅੱਜ ਰਾਤ {area} ਵਿੱਚ ਕੋਰੇ ਦਾ ਖ਼ਤਰਾ ਘੱਟ ਹੈ। ਘੱਟੋ-ਘੱਟ ਤਾਪਮਾਨ ਲਗਭਗ {min_temp} ਡਿਗਰੀ।",
        NO_DATA: "ਅੱਜ ਰਾਤ {area} ਲਈ ਤਾਜ਼ਾ ਮੌਸਮ ਅੰਕੜੇ ਉਪਲਬਧ ਨਹੀਂ ਹਨ, ਇਸ ਲਈ ਹਾਲੇ ਕੋਈ ਸਲਾਹ ਨਹੀਂ ਦਿੱਤੀ ਜਾ ਰਹੀ।",
    },
    "en": {
        HIGH: (
            "Frost warning: high risk of frost in {area} tonight. "
            "Lowest temperature about {min_temp} degrees, around {min_time}. "
            "Give the crop a light irrigation before {irrigate_by}."
        ),
        MODERATE: (
            "Frost watch: frost is possible in {area} tonight. "
            "Lowest temperature about {min_temp} degrees, around {min_time}. "
            "Keep an eye on the field and, if you can, irrigate lightly before {irrigate_by}."
        ),
        LOW: "Low frost risk in {area} tonight. Lowest temperature about {min_temp} degrees.",
        NO_DATA: "No fresh weather data for {area} tonight, so no advice is being given.",
    },
}


def spoken_time(hhmm: str | None, lang: str) -> str:
    """'21:00' -> 'रात 9 बजे' / 'ਰਾਤ 9 ਵਜੇ' / '9 PM'."""
    if not hhmm:
        return ""
    hour, minute = (int(x) for x in hhmm.split(":"))
    h12 = hour % 12 or 12
    clock = f"{h12}:{minute:02d}" if minute else f"{h12}"
    if lang == "en":
        return f"{clock} {'AM' if hour < 12 else 'PM'}"
    period = _PERIODS[lang][-1][1]  # night by default (20:00-03:59)
    for start, name in _PERIODS[lang]:
        if hour >= start:
            period = name
    if hour < 4:
        period = _PERIODS[lang][-1][1]
    return f"{period} {clock} {_OCLOCK[lang]}"


def render(assessment: Assessment, area: dict, lang: str) -> str:
    if lang not in LANGS:
        lang = "hi"
    template = TEMPLATES[lang][assessment.level]
    min_temp = "" if assessment.min_temp_c is None else str(round(assessment.min_temp_c))
    return template.format(
        area=area["name"][lang],
        min_temp=min_temp,
        min_time=spoken_time(assessment.min_temp_time, lang),
        irrigate_by=spoken_time(assessment.irrigate_by, lang),
    )
