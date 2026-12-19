/* "What to do tonight" + government help, shown for HIGH / MODERATE frost risk.
   Schemes are described only in general terms with links to official sites; eligibility,
   coverage and amounts change by state, crop and year, so we never quote figures here. */
(function () {
  "use strict";

  const TEXT = {
    title: { en: "What to do tonight, and where to get help", hi: "आज रात क्या करें, और मदद कहाँ मिलेगी", pa: "ਅੱਜ ਰਾਤ ਕੀ ਕਰੀਏ, ਅਤੇ ਮਦਦ ਕਿੱਥੋਂ ਮਿਲੇਗੀ" },
    actions: {
      en: [
        "Give the field a light irrigation in the evening, before the time shown. Moist soil holds warmth through the night.",
        "Cover nurseries and young plants with straw, or plastic low tunnels where you have them.",
        "Not sure what to do? Call the Kisan Call Centre at 1800-180-1551 (free) or your Krishi Vigyan Kendra (KVK).",
      ],
      hi: [
        "बताए गए समय से पहले, शाम को खेत में हल्की सिंचाई करें। नम मिट्टी रात भर गर्मी बनाए रखती है।",
        "नर्सरी और छोटे पौधों को पुआल से, या जहाँ हों वहाँ प्लास्टिक लो-टनल से ढकें।",
        "समझ न आए तो किसान कॉल सेंटर 1800-180-1551 (निःशुल्क) या अपने कृषि विज्ञान केंद्र (KVK) से बात करें।",
      ],
      pa: [
        "ਦੱਸੇ ਸਮੇਂ ਤੋਂ ਪਹਿਲਾਂ, ਸ਼ਾਮ ਨੂੰ ਖੇਤ ਵਿੱਚ ਹਲਕੀ ਸਿੰਚਾਈ ਕਰੋ। ਗਿੱਲੀ ਮਿੱਟੀ ਰਾਤ ਭਰ ਗਰਮੀ ਰੱਖਦੀ ਹੈ।",
        "ਨਰਸਰੀ ਅਤੇ ਛੋਟੇ ਪੌਦਿਆਂ ਨੂੰ ਪਰਾਲੀ ਨਾਲ, ਜਾਂ ਜਿੱਥੇ ਹੋਣ ਉੱਥੇ ਪਲਾਸਟਿਕ ਲੋ-ਟਨਲ ਨਾਲ ਢੱਕੋ।",
        "ਸਮਝ ਨਾ ਆਵੇ ਤਾਂ ਕਿਸਾਨ ਕਾਲ ਸੈਂਟਰ 1800-180-1551 (ਮੁਫ਼ਤ) ਜਾਂ ਆਪਣੇ ਕ੍ਰਿਸ਼ੀ ਵਿਗਿਆਨ ਕੇਂਦਰ (KVK) ਨਾਲ ਗੱਲ ਕਰੋ।",
      ],
    },
    schemesTitle: { en: "Government support (check details with your state office)", hi: "सरकारी सहायता (विवरण अपने राज्य कार्यालय से जाँचें)", pa: "ਸਰਕਾਰੀ ਸਹਾਇਤਾ (ਵੇਰਵਾ ਆਪਣੇ ਰਾਜ ਦਫ਼ਤਰ ਤੋਂ ਜਾਂਚੋ)" },
    schemes: [
      { name: "IMD · Gramin Krishi Mausam Sewa · Meghdoot", url: "https://mausam.imd.gov.in",
        en: "Official cold-wave and ground-frost warnings and crop advisories for your district.",
        hi: "आपके ज़िले के लिए शीत लहर, पाला चेतावनी और फ़सल सलाह।",
        pa: "ਤੁਹਾਡੇ ਜ਼ਿਲ੍ਹੇ ਲਈ ਸੀਤ ਲਹਿਰ, ਕੋਰਾ ਚੇਤਾਵਨੀ ਅਤੇ ਫ਼ਸਲ ਸਲਾਹ।" },
      { name: "PMFBY and RWBCIS (crop insurance)", url: "https://pmfby.gov.in",
        en: "Insurance for notified crops. Whether frost or low temperature is covered depends on your state, crop and season: check before relying on it. Report losses within the time your policy sets.",
        hi: "अधिसूचित फ़सलों का बीमा। पाला या कम तापमान कवर है या नहीं, यह राज्य, फ़सल और मौसम पर निर्भर है: पहले जाँचें। नुकसान की सूचना पॉलिसी के समय में दें।",
        pa: "ਨੋਟੀਫਾਈ ਫ਼ਸਲਾਂ ਦਾ ਬੀਮਾ। ਕੋਰਾ ਜਾਂ ਘੱਟ ਤਾਪਮਾਨ ਕਵਰ ਹੈ ਜਾਂ ਨਹੀਂ, ਇਹ ਰਾਜ, ਫ਼ਸਲ ਅਤੇ ਮੌਸਮ ਉੱਤੇ ਨਿਰਭਰ ਹੈ: ਪਹਿਲਾਂ ਜਾਂਚੋ। ਨੁਕਸਾਨ ਦੀ ਸੂਚਨਾ ਪਾਲਿਸੀ ਦੇ ਸਮੇਂ ਵਿੱਚ ਦਿਓ।" },
      { name: "MIDH (protected cultivation)", url: "https://midh.gov.in",
        en: "Help with low tunnels, net houses, polyhouses and drip irrigation. Eligibility and support vary: ask your state horticulture department.",
        hi: "लो-टनल, नेट हाउस, पॉलीहाउस और ड्रिप सिंचाई के लिए सहायता। पात्रता अलग-अलग है: राज्य बागवानी विभाग से पूछें।",
        pa: "ਲੋ-ਟਨਲ, ਨੈੱਟ ਹਾਊਸ, ਪੌਲੀਹਾਊਸ ਅਤੇ ਡ੍ਰਿਪ ਸਿੰਚਾਈ ਲਈ ਸਹਾਇਤਾ। ਯੋਗਤਾ ਵੱਖ-ਵੱਖ ਹੈ: ਰਾਜ ਬਾਗਬਾਨੀ ਵਿਭਾਗ ਤੋਂ ਪੁੱਛੋ।" },
      { name: "State disaster relief (SDRF)", url: "https://agriwelfare.gov.in",
        en: "After severe, officially notified frost damage, relief may be available through the state agriculture or revenue department. It is not automatic.",
        hi: "गंभीर और आधिकारिक रूप से घोषित पाले के नुकसान के बाद राज्य कृषि या राजस्व विभाग से राहत मिल सकती है। यह अपने आप नहीं मिलती।",
        pa: "ਗੰਭੀਰ ਅਤੇ ਸਰਕਾਰੀ ਤੌਰ 'ਤੇ ਐਲਾਨੇ ਕੋਰੇ ਦੇ ਨੁਕਸਾਨ ਤੋਂ ਬਾਅਦ ਰਾਜ ਖੇਤੀਬਾੜੀ ਜਾਂ ਮਾਲ ਵਿਭਾਗ ਤੋਂ ਰਾਹਤ ਮਿਲ ਸਕਦੀ ਹੈ। ਇਹ ਆਪਣੇ ਆਪ ਨਹੀਂ ਮਿਲਦੀ।" },
    ],
    record: { en: "Frost record for this night (print / save as PDF)", hi: "इस रात का पाला रिकॉर्ड (प्रिंट / PDF)", pa: "ਇਸ ਰਾਤ ਦਾ ਕੋਰਾ ਰਿਕਾਰਡ (ਪ੍ਰਿੰਟ / PDF)" },
  };

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => (k === "class" ? (node.className = v) : k === "text" ? (node.textContent = v) : node.setAttribute(k, v)));
    (children || []).forEach((c) => c && node.appendChild(c));
    return node;
  }

  /** Help panel for a risk level; returns null for LOW / NO_DATA. recordUrl is optional. */
  function panel(level, lang, recordUrl) {
    if (level !== "HIGH" && level !== "MODERATE") return null;
    lang = TEXT.title[lang] ? lang : "en";
    const details = el("details", { class: "help" + (level === "HIGH" ? " open-high" : "") }, [
      el("summary", { text: "🛟 " + TEXT.title[lang] }),
      el("ol", { class: "help-actions" }, TEXT.actions[lang].map((t) => el("li", { text: t }))),
      el("p", { class: "help-sub", text: TEXT.schemesTitle[lang] }),
      el("ul", { class: "help-schemes" }, TEXT.schemes.map((s) => el("li", {}, [
        el("a", { href: s.url, target: "_blank", rel: "noopener", text: s.name }),
        document.createTextNode(" · " + s[lang]),
      ]))),
      recordUrl ? el("p", {}, [el("a", { href: recordUrl, target: "_blank", rel: "noopener", text: "📄 " + TEXT.record[lang] })]) : null,
    ]);
    if (level === "HIGH") details.open = true;
    return details;
  }

  window.PalaHelp = { panel };
})();
