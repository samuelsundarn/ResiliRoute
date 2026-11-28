"""Multilingual message templates (English, Hindi, Tamil, Telugu) used when Gemini is offline."""

LANGS = {"en": "English", "hi": "हिन्दी", "ta": "தமிழ்", "te": "తెలుగు"}

MODE = {
    "flight": {"en": "flight", "hi": "उड़ान", "ta": "விமானம்", "te": "విమానం"},
    "train": {"en": "train", "hi": "ट्रेन", "ta": "ரயில்", "te": "రైలు"},
}

NOTIFY = {
    "rebooked": {
        "en": "Hi {name}, due to {reason} your {mode} {trip} {orig}→{dest} is {status}. We've already rebooked you on {new} departing {time}. Tap to accept or pick another option: {link}",
        "hi": "नमस्ते {name}, {reason} के कारण आपकी {mode} {trip} {orig}→{dest} {status}। हमने आपको {new} पर बुक कर दिया है, प्रस्थान {time}। स्वीकार करें या दूसरा विकल्प चुनें: {link}",
        "ta": "வணக்கம் {name}, {reason} காரணமாக உங்கள் {mode} {trip} {orig}→{dest} {status}. உங்களை {new} இல் மாற்றியுள்ளோம், புறப்பாடு {time}. ஏற்க அல்லது வேறு விருப்பம் தேர்வு செய்ய: {link}",
        "te": "నమస్తే {name}, {reason} కారణంగా మీ {mode} {trip} {orig}→{dest} {status}. మిమ్మల్ని {new} లో రీబుక్ చేశాము, బయలుదేరే సమయం {time}. అంగీకరించండి లేదా వేరే ఎంపిక ఎంచుకోండి: {link}",
    },
    "rail": {
        "en": "Hi {name}, {reason} has cut runway capacity. Your flight {trip} to {dest} is replaced by train {new}, departing New Delhi station {time}. A shuttle leaves T3 Gate 6 every 20 min. Details: {link}",
        "hi": "नमस्ते {name}, {reason} के कारण उड़ानें सीमित हैं। {dest} के लिए आपकी उड़ान {trip} के स्थान पर ट्रेन {new} है, नई दिल्ली स्टेशन से प्रस्थान {time}। T3 गेट 6 से हर 20 मिनट में शटल। विवरण: {link}",
        "ta": "வணக்கம் {name}, {reason} காரணமாக விமான சேவை குறைக்கப்பட்டுள்ளது. {dest} செல்லும் உங்கள் விமானம் {trip} க்கு பதிலாக ரயில் {new}, புது டெல்லி நிலையத்திலிருந்து {time}. T3 கேட் 6 இலிருந்து 20 நிமிடத்திற்கு ஒருமுறை ஷட்டில். விவரம்: {link}",
        "te": "నమస్తే {name}, {reason} కారణంగా విమాన సేవలు తగ్గాయి. {dest} కి మీ విమానం {trip} బదులుగా రైలు {new}, న్యూ ఢిల్లీ స్టేషన్ నుండి {time} కి బయలుదేరుతుంది. T3 గేట్ 6 నుండి ప్రతి 20 నిమిషాలకు షటిల్. వివరాలు: {link}",
    },
    "delayed": {
        "en": "Hi {name}, due to {reason} your {mode} {trip} {orig}→{dest} is delayed. Revised time {time} (was {old}). Free change or refund: {link}",
        "hi": "नमस्ते {name}, {reason} के कारण आपकी {mode} {trip} {orig}→{dest} में देरी है। नया समय {time} (पहले {old})। मुफ़्त बदलाव या रिफंड: {link}",
        "ta": "வணக்கம் {name}, {reason} காரணமாக உங்கள் {mode} {trip} {orig}→{dest} தாமதமாகியுள்ளது. புதிய நேரம் {time} (முன்பு {old}). இலவச மாற்றம் அல்லது பணம் திரும்ப: {link}",
        "te": "నమస్తే {name}, {reason} కారణంగా మీ {mode} {trip} {orig}→{dest} ఆలస్యమైంది. కొత్త సమయం {time} (ముందు {old}). ఉచిత మార్పు లేదా రీఫండ్: {link}",
    },
    "none": {
        "en": "Hi {name}, due to {reason} we could not find a same-day option to {dest}. A hotel is booked for you and you're confirmed on the first morning departure. Choose train, other options or refund: {link}",
        "hi": "नमस्ते {name}, {reason} के कारण आज {dest} के लिए कोई विकल्प नहीं मिला। आपके लिए होटल बुक है और कल सुबह की पहली उड़ान पक्की है। ट्रेन, अन्य विकल्प या रिफंड: {link}",
        "ta": "வணக்கம் {name}, {reason} காரணமாக இன்று {dest} செல்ல விருப்பம் இல்லை. உங்களுக்கு ஹோட்டல் முன்பதிவு செய்யப்பட்டுள்ளது, நாளை காலை முதல் விமானம் உறுதி. மற்ற விருப்பங்கள் அல்லது பணம் திரும்ப: {link}",
        "te": "నమస్తే {name}, {reason} కారణంగా ఈ రోజు {dest} కి ఎంపిక దొరకలేదు. మీకు హోటల్ బుక్ చేశాము, రేపు ఉదయం మొదటి విమానం ఖరారు. ఇతర ఎంపికలు లేదా రీఫండ్: {link}",
    },
}

STATUS = {
    "cancelled": {"en": "cancelled", "hi": "रद्द हो गई है", "ta": "ரத்து செய்யப்பட்டது", "te": "రద్దు చేయబడింది"},
    "missed": {"en": "arriving too late for your connection", "hi": "देर से पहुँच रही है, कनेक्शन छूट जाएगा",
               "ta": "தாமதமாக வருவதால் இணைப்பு தவறும்", "te": "ఆలస్యంగా వస్తోంది, కనెక్షన్ తప్పుతుంది"},
}

REASON = {
    "storm": {"en": "a thunderstorm at Delhi", "hi": "दिल्ली में आंधी-तूफ़ान", "ta": "டெல்லியில் இடியுடன் கூடிய புயல்",
              "te": "ఢిల్లీలో ఉరుములతో కూడిన తుఫాను"},
    "ils": {"en": "a landing-system fault at Delhi", "hi": "दिल्ली में लैंडिंग सिस्टम की खराबी",
            "ta": "டெல்லியில் தரையிறங்கும் அமைப்பு கோளாறு", "te": "ఢిల్లీలో ల్యాండింగ్ వ్యవస్థ లోపం"},
    "fog": {"en": "dense fog", "hi": "घने कोहरे", "ta": "அடர்ந்த மூடுபனி", "te": "దట్టమైన పొగమంచు"},
    "strike": {"en": "an industrial action", "hi": "हड़ताल", "ta": "வேலைநிறுத்தம்", "te": "సమ్మె"},
    "other": {"en": "an operational disruption", "hi": "परिचालन बाधा", "ta": "செயல்பாட்டு இடையூறு",
              "te": "కార్యాచరణ అంతరాయం"},
    "signal": {"en": "a signal failure near Rewari", "hi": "रेवाड़ी के पास सिग्नल खराबी",
               "ta": "ரேவாரி அருகே சிக்னல் கோளாறு", "te": "రేవారి సమీపంలో సిగ్నల్ లోపం"},
}

KIOSK = {
    "hello": {"en": "Hello! I'm the ResiliRoute travel assistant. Please tell me your 6-character PNR.",
              "hi": "नमस्ते! मैं ResiliRoute यात्रा सहायक हूँ। कृपया अपना 6 अक्षरों का PNR बताइए।",
              "ta": "வணக்கம்! நான் ResiliRoute பயண உதவியாளர். உங்கள் 6 எழுத்து PNR ஐ சொல்லுங்கள்.",
              "te": "నమస్తే! నేను ResiliRoute ప్రయాణ సహాయకుడిని. దయచేసి మీ 6 అక్షరాల PNR చెప్పండి."},
    "not_found": {"en": "I couldn't find that PNR. Could you say it again, letter by letter?",
                  "hi": "यह PNR नहीं मिला। कृपया एक-एक अक्षर करके फिर से बताइए।",
                  "ta": "அந்த PNR கிடைக்கவில்லை. ஒவ்வொரு எழுத்தாக மீண்டும் சொல்லுங்கள்.",
                  "te": "ఆ PNR దొరకలేదు. దయచేసి ఒక్కో అక్షరం మళ్ళీ చెప్పండి."},
    "status": {"en": "{name}, your {mode} {trip} to {dest} is {status}. {offer}",
               "hi": "{name}, {dest} के लिए आपकी {mode} {trip} {status}। {offer}",
               "ta": "{name}, {dest} செல்லும் உங்கள் {mode} {trip} {status}. {offer}",
               "te": "{name}, {dest} కి మీ {mode} {trip} {status}. {offer}"},
    "offer": {"en": "I can move you to {new} departing {time}. Shall I confirm?",
              "hi": "मैं आपको {new} पर भेज सकता हूँ, प्रस्थान {time}। क्या पक्का करूँ?",
              "ta": "உங்களை {new} இல் மாற்றலாம், புறப்பாடு {time}. உறுதி செய்யட்டுமா?",
              "te": "మిమ్మల్ని {new} కి మార్చగలను, బయలుదేరే సమయం {time}. నిర్ధారించమంటారా?"},
    "confirmed": {"en": "Done! You're confirmed on {new} at {time}. Your new boarding pass is on its way to your phone.",
                  "hi": "हो गया! आप {new} पर {time} के लिए पक्के हैं। नया बोर्डिंग पास आपके फ़ोन पर भेजा जा रहा है।",
                  "ta": "முடிந்தது! {new} இல் {time} க்கு உறுதி செய்யப்பட்டது. புதிய போர்டிங் பாஸ் உங்கள் போனுக்கு அனுப்பப்படுகிறது.",
                  "te": "అయిపోయింది! {new} లో {time} కి ఖరారు చేశాము. కొత్త బోర్డింగ్ పాస్ మీ ఫోన్‌కు వస్తోంది."},
    "refund": {"en": "Your refund of the unused segment has been initiated. It will reach your original payment method in 5-7 days.",
               "hi": "आपके अप्रयुक्त हिस्से का रिफंड शुरू हो गया है। यह 5-7 दिनों में आपके मूल भुगतान माध्यम में पहुँचेगा।",
               "ta": "பயன்படுத்தாத பகுதிக்கான பணம் திரும்ப அளிப்பு தொடங்கப்பட்டது. 5-7 நாட்களில் உங்கள் கணக்கில் வரும்.",
               "te": "ఉపయోగించని భాగానికి రీఫండ్ ప్రారంభించాము. 5-7 రోజుల్లో మీ ఖాతాకు వస్తుంది."},
    "no_train": {"en": "There is no train option for this route, but {offer}",
                 "hi": "इस रूट पर ट्रेन विकल्प नहीं है, लेकिन {offer}",
                 "ta": "இந்த வழியில் ரயில் இல்லை, ஆனால் {offer}",
                 "te": "ఈ మార్గంలో రైలు లేదు, కానీ {offer}"},
    "ok": {"en": "Your journey is on time. Have a pleasant trip!", "hi": "आपकी यात्रा समय पर है। शुभ यात्रा!",
           "ta": "உங்கள் பயணம் சரியான நேரத்தில் உள்ளது. இனிய பயணம்!", "te": "మీ ప్రయాణం సమయానికే ఉంది. శుభ ప్రయాణం!"},
    "help": {"en": "I can check status, rebook, move you to a train, or start a refund. What would you like?",
             "hi": "मैं स्थिति बता सकता हूँ, दोबारा बुक कर सकता हूँ, ट्रेन में भेज सकता हूँ या रिफंड शुरू कर सकता हूँ।",
             "ta": "நிலை பார்க்க, மறுபதிவு, ரயிலுக்கு மாற்ற அல்லது பணம் திரும்ப பெற உதவலாம்.",
             "te": "స్థితి చెప్పగలను, రీబుక్ చేయగలను, రైలుకు మార్చగలను లేదా రీఫండ్ ప్రారంభించగలను."},
}

KEYWORDS = {
    "yes": ["yes", "yeah", "ok", "okay", "confirm", "sure", "हाँ", "हां", "ठीक", "जी", "சரி", "ஆம்", "ஆமாம்", "అవును", "సరే"],
    "train": ["train", "rail", "ट्रेन", "रेल", "ரயில்", "రైలు"],
    "refund": ["refund", "money back", "cancel my", "रिफंड", "पैसे", "பணம்", "ரீஃபண்ட்", "రీఫండ్", "డబ్బు"],
    "rebook": ["rebook", "change", "another", "next", "other", "बदल", "दूसरी", "अगली", "மாற்ற", "வேறு", "మార్చ", "వేరే"],
    "status": ["status", "when", "delay", "स्थिति", "कब", "देरी", "நிலை", "எப்போது", "స్థితి", "ఎప్పుడు"],
}


def t(table, key, lang, **kw):
    d = table[key]
    s = d.get(lang) or d["en"]
    try:
        return s.format(**kw)
    except KeyError:
        return s
