"""Fixed service replies; localized copy needs review by fluent speakers before production."""

from apps.messaging.enums import Channel
from apps.messaging.languages import WHATSAPP_LANGUAGES


TEMPLATES = {
    "consent_prompt": {
        "en": "Terra Range: reply YES to get pasture and water alerts by SMS. Reply STOP anytime to opt out, HELP for help.",
        "sw": "Terra Range: jibu NDIYO kupokea tahadhari za malisho na maji kwa SMS. Jibu ACHA kujiondoa, MSAADA kwa usaidizi.",
    },
    "welcome": {
        "en": "Terra Range: you are subscribed to pasture and water alerts. Reply HELP for help or STOP to opt out.",
        "sw": "Terra Range: umejiandikisha kupokea tahadhari za malisho na maji. Jibu MSAADA kwa usaidizi au ACHA kujiondoa.",
    },
    "stop_confirmation": {
        "en": "Terra Range: you are unsubscribed and will get no more alerts. Reply JOIN to subscribe again.",
        "sw": "Terra Range: umejiondoa na hutapokea tahadhari zaidi. Jibu JIUNGE kujiandikisha tena.",
    },
    "help": {
        "en": "Terra Range sends pasture and water alerts. Reply JOIN to subscribe, YES to confirm, STOP to opt out.",
        "sw": "Terra Range hutuma tahadhari za malisho na maji. Jibu JIUNGE kujiandikisha, NDIYO kuthibitisha, ACHA kujiondoa.",
    },
}

WHATSAPP_TEMPLATES = {
    "consent_prompt": {
        "en": "Terra Range: reply YES to get pasture and water alerts on WhatsApp. After YES, we will guide you through ward setup and available commands. Reply STOP anytime to opt out, HELP for help.",
        "sw": "Terra Range: jibu NDIYO kupokea tahadhari za malisho na maji kupitia WhatsApp. Baada ya NDIYO, tutakuongoza kuchagua wadi na kukuonyesha amri. Jibu ACHA wakati wowote kujiondoa, MSAADA kwa usaidizi.",
        "ar": "Terra Range: أرسل نعم لتلقي تنبيهات المراعي والمياه عبر واتساب. بعد التأكيد سنرشدك لاختيار منطقتك ونعرض الأوامر المتاحة. أرسل إيقاف لإلغاء الاشتراك أو مساعدة للمساعدة.",
        "am": "Terra Range: የግጦሽና የውሃ ማሳወቂያዎችን በWhatsApp ለመቀበል አዎ ብለው ይመልሱ። ከዚያ በኋላ አካባቢዎን እንዲመርጡ እና ትዕዛዞችን እንመራዎታለን። ለመተው አቁም ይላኩ።",
        "so": "Terra Range: ku jawaab HAA si aad WhatsApp uga hesho digniinaha daaqa iyo biyaha. Kadib waxaan kaa caawin doonaa doorashada deegaanka iyo amarada la heli karo. JOOJI si aad uga baxdo, CAAWIMAAD si aad u hesho caawimo.",
        "om": "Terra Range: akeekkachiisa dheeraa fi bishaan WhatsApp irratti argachuuf EEYYEE jedhaa deebisaa. Sana booda naannoo filachuu fi ajajoota fayyadamuu irratti isin qajeelchina. Dhaabuuf DHAABI, gargaarsaaf GARGAARSA jedhaa ergaa.",
    },
    "welcome": {
        "en": "Terra Range: you are subscribed to pasture and water alerts on WhatsApp.",
        "sw": "Terra Range: umejiandikisha kupokea tahadhari za malisho na maji kupitia WhatsApp.",
        "ar": "Terra Range: تم تسجيلك لتلقي تنبيهات المراعي والمياه عبر واتساب.",
        "am": "Terra Range: በWhatsApp የግጦሽና የውሃ ማሳወቂያዎችን ለመቀበል ተመዝግበዋል።",
        "so": "Terra Range: waxaad iska diiwaangelisay digniinaha daaqa iyo biyaha ee WhatsApp.",
        "om": "Terra Range: akeekkachiisa dheeraa fi bishaan WhatsApp irratti argachuuf galmooftaniittu.",
    },
    "stop_confirmation": {
        "en": "Terra Range: you are unsubscribed from WhatsApp alerts and will get no more alerts on WhatsApp. Reply JOIN to subscribe again.",
        "sw": "Terra Range: umejiondoa kwenye tahadhari za WhatsApp na hutapokea tahadhari zaidi kupitia WhatsApp. Jibu JIUNGE kujiandikisha tena.",
        "ar": "Terra Range: ألغيت اشتراكك في تنبيهات واتساب ولن تصلك تنبيهات أخرى. أرسل انضمام للاشتراك مجددًا.",
        "am": "Terra Range: ከWhatsApp ማሳወቂያዎች ወጥተዋል፤ ተጨማሪ ማሳወቂያ አይደርስዎትም። እንደገና ለመመዝገብ JOIN ይላኩ።",
        "so": "Terra Range: waad ka baxday digniinaha WhatsApp mana heli doontid digniino kale. JOIN ku noqo si aad mar kale isu diiwaangeliso.",
        "om": "Terra Range: akeekkachiisa WhatsApp irraa baataniittu; akeekkachiisni biraa isin hin ga'u. Deebi'anii galmaa'uuf JOIN ergaa.",
    },
    "help": {
        "en": "Terra Range sends pasture and water alerts on WhatsApp. Help:",
        "sw": "Terra Range hutuma tahadhari za malisho na maji kupitia WhatsApp. Msaada:",
        "ar": "Terra Range: مساعدة واتساب لتنبيهات المراعي والمياه.",
        "am": "Terra Range: ስለ WhatsApp የግጦሽና የውሃ ማሳወቂያዎች እገዛ።",
        "so": "Terra Range: caawimo ku saabsan digniinaha daaqa iyo biyaha ee WhatsApp.",
        "om": "Terra Range: gargaarsa akeekkachiisa dheeraa fi bishaan WhatsApp.",
    },
}

_WHATSAPP_COMMAND_GUIDE = {
    "en": (
        "Commands: MENU (show this guide), TREND (pasture summary), "
        "LOCATION (choose or change ward), STATUS (service status), "
        "HELP (this guide), STOP (unsubscribe). To rejoin, send JOIN then YES. "
        "Send LANGUAGE to change language. During ward selection, reply with an option number, MORE or BACK."
    ),
    "sw": (
        "Amri: MENYU (mwongozo huu), MALISHO (muhtasari wa malisho), "
        "ENEO (chagua au badilisha wadi), HALI (hali ya huduma), "
        "MSAADA (mwongozo huu), ACHA (jiondoe). Kujiunga tena, tuma JIUNGE kisha NDIYO. "
        "Tuma LUGHA kubadilisha lugha. Unapochagua wadi, jibu nambari, ZAIDI au NYUMA."
    ),
    "ar": (
        "الأوامر: قائمة (هذا الدليل)، اتجاه (ملخص المراعي)، موقع (اختيار أو تغيير المنطقة)، "
        "حالة (حالة الخدمة)، مساعدة (هذا الدليل)، إيقاف (إلغاء الاشتراك). "
        "للانضمام مجددًا أرسل JOIN ثم نعم. أرسل لغة لتغيير اللغة. أثناء اختيار المنطقة أرسل رقمًا أو المزيد أو رجوع."
    ),
    "am": (
        "ትዕዛዞች: ምናሌ (ይህ መመሪያ)፣ አዝማሚያ (የግጦሽ ማጠቃለያ)፣ አካባቢ (አካባቢ ለመምረጥ/ለመቀየር)፣ "
        "ሁኔታ (የአገልግሎት ሁኔታ)፣ እርዳታ፣ አቁም (ለመውጣት)። ቋንቋ ለመቀየር ቋንቋ ይላኩ። "
        "እንደገና ለመመዝገብ JOIN ከዚያ አዎ ይላኩ። አካባቢ ሲመርጡ ቁጥር፣ ተጨማሪ ወይም ተመለስ ይላኩ።"
    ),
    "so": (
        "Amarrada: LIIS (hagahan), ISBEDDEL (soo koobidda daaqa), GOOBTA (door/beddel deegaan), "
        "XAALAD (xaaladda adeegga), CAAWIMAAD, JOOJI (ka bax). Luuqadda ku beddel LUQAD. Dib isu diiwaangeli JOIN kadib HAA. "
        "Markaad deegaan dooranayso, ku jawaab lambar, BADAN ama DIB U NOQO."
    ),
    "om": (
        "Ajajoota: TARTIIBA (qajeelfama kana), JIJJIRAMA (cuunfaa dheeraa), BAKKA (naannoo filadhu/jijjiiri), "
        "HAALA (haala tajaajilaa), GARGAARSA, DHAABI (ba'i). Afaan jijjiiruuf AFAAN ergaa. Deebi'anii galmaa'uuf JOIN booda EEYYEE ergaa. "
        "Naannoo yeroo filattan lakkoofsa, DABALATA ykn DEEBI I ergaa."
    ),
}


def render(purpose, language="en", *, channel=Channel.SMS):
    templates = WHATSAPP_TEMPLATES if channel == Channel.WHATSAPP else TEMPLATES
    options = templates[str(purpose)]
    text = options.get(language) or options["en"]
    if channel == Channel.WHATSAPP and str(purpose) in {"welcome", "help"}:
        text = f"{text}\n\n{_whatsapp_command_guide(language)}"
    return text


def _whatsapp_command_guide(language):
    return _WHATSAPP_COMMAND_GUIDE.get(language) or _WHATSAPP_COMMAND_GUIDE["en"]


def render_whatsapp_language_prompt():
    names = "\n".join(
        f"{number}. {label}"
        for number, (_, label) in enumerate(WHATSAPP_LANGUAGES, start=1)
    )
    return (
        "Choose language / Chagua lugha / اختر اللغة / ቋንቋ ይምረጡ / "
        "Dooro luqad / Afaan filadhu:\n"
        f"{names}\n"
        "Reply with a number (1-6). Reply STOP to cancel."
    )


def render_whatsapp_language_saved(language):
    return {
        "en": "Terra Range: WhatsApp language updated.",
        "sw": "Terra Range: lugha ya WhatsApp imebadilishwa.",
        "ar": "Terra Range: تم تغيير لغة واتساب.",
        "am": "Terra Range: የWhatsApp ቋንቋ ተቀይሯል።",
        "so": "Terra Range: luuqadda WhatsApp waa la beddelay.",
        "om": "Terra Range: afaan WhatsApp jijjiirameera.",
    }.get(language, "Terra Range: WhatsApp language updated.")


# --- Location conversation (dynamic text: the options come from the Location tree) ---

_LOCATION_TEXT = {
    "en": {
        "ask": "Terra Range: which {level} are you in? Select by replying with its number:",
        "more": "MORE for more options",
        "back": "BACK to go one step back",
        "unlisted": "0 if {name} is as close as you can say",
        "sorry": "Sorry, we did not understand that.",
        "saved": "Terra Range: registered for {label}. TREND=summary; STATUS=conditions; LOCATION=change; STOP=opt out.",
    },
    "sw": {
        "ask": "Terra Range: uko {level} gani? Jibu kwa nambari:",
        "reply": "Jibu",
        "more": "ZAIDI kwa chaguo zaidi",
        "back": "NYUMA kurudi nyuma",
        "unlisted": "0 ikiwa {name} ndio eneo la karibu zaidi",
        "sorry": "Samahani, hatukuelewa.",
        "saved": "Terra Range: asante. Umesajiliwa kwa {label}. TREND=muhtasari; HALI=sasa; ENEO=badili; ACHA=acha SMS.",
    },
    "ar": {
        "ask": "Terra Range: في أي {level} تقيم؟ اختر بالرد برقم:",
        "reply": "أرسل",
        "more": "المزيد لخيارات أخرى",
        "back": "رجوع خطوة واحدة",
        "unlisted": "0 إذا كان {name} أقرب منطقة تعرفها",
        "sorry": "عذرًا، لم نفهم ردك.",
        "saved": "Terra Range: تم التسجيل في {label}. أرسل اتجاه للملخص، حالة للحالة، موقع للتغيير، أو إيقاف للخروج.",
    },
    "am": {
        "ask": "Terra Range: በየትኛው {level} ውስጥ ነዎት? ቁጥሩን በመላክ ይምረጡ:",
        "reply": "ይመልሱ",
        "more": "ለተጨማሪ ምርጫዎች ተጨማሪ",
        "back": "አንድ ደረጃ ለመመለስ ተመለስ",
        "unlisted": "0 ከ{name} የበለጠ ቅርብ ቦታ ካላወቁ",
        "sorry": "ይቅርታ፣ መልዕክትዎን አልተረዳንም።",
        "saved": "Terra Range: በ{label} ተመዝግበዋል። ለማጠቃለያ አዝማሚያ፣ ለሁኔታ ሁኔታ፣ ለመቀየር አካባቢ፣ ለመውጣት አቁም ይላኩ።",
    },
    "so": {
        "ask": "Terra Range: {level} kee baad ku jirtaa? Dooro adigoo lambarka ku jawaabaya:",
        "reply": "Ku jawaab",
        "more": "BADAN si aad u aragto doorashooyin kale",
        "back": "DIB U NOQO si aad hal tallaabo ugu laabato",
        "unlisted": "0 haddii {name} yahay meesha kuugu dhow ee aad taqaan",
        "sorry": "Waan ka xunnahay, jawaabtaada ma fahmin.",
        "saved": "Terra Range: waxaa lagaa diiwaangeliyey {label}. ISBEDDEL=soo koobid; XAALAD=xaalad; GOOBTA=beddel; JOOJI=ka bax.",
    },
    "om": {
        "ask": "Terra Range: {level} kam keessa jiraattu? Lakkoofsaan filadhaa:",
        "reply": "Deebii kenni",
        "more": "DABALATA filannoowwan dabalataaf",
        "back": "DEEBI I sadarkaa tokko duubatti deemuuf",
        "unlisted": "0 yoo {name} bakka isin beektan keessaa isa dhihoo ta'e",
        "sorry": "Dhiifama, deebii keessan hin hubanne.",
        "saved": "Terra Range: {label} keessatti galmooftaniittu. JIJJIRAMA=cuunfaa; HAALA=haala; BAKKA=filannoo jijjiiri; DHAABI=ba'i.",
    },
}

_LOCATION_LEVELS = {
    "en": {"county": "county", "sub-county": "sub county", "ward": "ward"},
    "sw": {"county": "kaunti", "sub-county": "tarafa", "ward": "wadi"},
    "ar": {"county": "المحافظة", "sub-county": "المنطقة الفرعية", "ward": "الحي"},
    "am": {"county": "ካውንቲ", "sub-county": "ክፍለ አስተዳደር", "ward": "ወረዳ"},
    "so": {"county": "gobol", "sub-county": "degmo", "ward": "waax"},
    "om": {"county": "godina", "sub-county": "aanaa", "ward": "ganda"},
}


def _text(language):
    return _LOCATION_TEXT.get(language) or _LOCATION_TEXT["en"]


def render_location_prompt(language, *, level, options, more=False, back=False, unlisted_name="", sorry=False):
    """The numbered question for one page of options. ``options`` is a list of display names."""
    t = _text(language)
    normalized_level = level.casefold().replace("_", "-")
    localized_levels = _LOCATION_LEVELS.get(language) or _LOCATION_LEVELS["en"]
    display_level = localized_levels.get(normalized_level, level.replace("_", " "))
    lines = [t["ask"].format(level=display_level)]
    lines += [f"{number}. {name}" for number, name in enumerate(options, start=1)]
    footer = []
    if more:
        footer.append(t["more"])
    if back:
        footer.append(t["back"])
    if unlisted_name:
        footer.append(t["unlisted"].format(name=unlisted_name))
    if footer:
        lines.append(t.get("reply", "Reply") + " " + "; ".join(footer) + ".")
    body = "\n".join(lines)
    return f"{t['sorry']}\n{body}" if sorry else body


def render_location_saved(language, label):
    return _text(language)["saved"].format(label=label)


_WHATSAPP_TEXT = {
    "en": {
        "menu": (
            "Terra Range: selected ward: {label}. "
            "Reply TREND for a pasture summary, LOCATION to change ward, or HELP."
        ),
        "ward_required": (
            "Terra Range: please select a ward before requesting pasture summaries. "
            "Reply LOCATION to choose a ward."
        ),
        "locations_unavailable": "Terra Range: ward selection is temporarily unavailable. Please try again later.",
        "summary_unavailable": "Terra Range: pasture summaries are temporarily unavailable. Please try again later.",
    },
    "sw": {
        "menu": (
            "Terra Range: wadi uliyochagua: {label}. "
            "Jibu TREND kwa muhtasari wa malisho, ENEO kubadilisha wadi, au MSAADA."
        ),
        "ward_required": (
            "Terra Range: tafadhali chagua wadi kabla ya kuomba muhtasari wa malisho. "
            "Jibu ENEO kuchagua wadi."
        ),
        "locations_unavailable": "Terra Range: uchaguzi wa wadi haupatikani kwa sasa. Tafadhali jaribu tena baadaye.",
        "summary_unavailable": "Terra Range: muhtasari wa malisho haupatikani kwa sasa. Tafadhali jaribu tena baadaye.",
    },
    "ar": {
        "menu": "Terra Range: الحي المحدد: {label}. أرسل اتجاه لملخص المراعي أو موقع لتغيير المنطقة أو قائمة لعرض الأوامر.",
        "ward_required": "Terra Range: اختر حيًا قبل طلب ملخص المراعي. أرسل موقع لاختيار منطقة.",
        "locations_unavailable": "Terra Range: اختيار المنطقة غير متاح مؤقتًا. حاول مرة أخرى لاحقًا.",
        "summary_unavailable": "Terra Range: ملخص المراعي غير متاح مؤقتًا. حاول مرة أخرى لاحقًا.",
    },
    "am": {
        "menu": "Terra Range: የተመረጠው ወረዳ: {label}. ለግጦሽ ማጠቃለያ አዝማሚያ፣ አካባቢ ለመቀየር ወይም ምናሌ ይላኩ።",
        "ward_required": "Terra Range: የግጦሽ ማጠቃለያ ከመጠየቅዎ በፊት ወረዳ ይምረጡ። አካባቢ ይላኩ።",
        "locations_unavailable": "Terra Range: የአካባቢ ምርጫ ለጊዜው አይገኝም። ቆይተው እንደገና ይሞክሩ።",
        "summary_unavailable": "Terra Range: የግጦሽ ማጠቃለያ ለጊዜው አይገኝም። ቆይተው እንደገና ይሞክሩ።",
    },
    "so": {
        "menu": "Terra Range: deegaanka la doortay: {label}. ISBEDDEL u dir soo koobidda daaqa, GOOBTA si aad u beddesho, ama LIIS.",
        "ward_required": "Terra Range: dooro waax ka hor intaadan codsan soo koobid. GOOBTA u dir si aad deegaan u doorato.",
        "locations_unavailable": "Terra Range: doorashada deegaanka hadda ma shaqaynayso. Mar kale isku day.",
        "summary_unavailable": "Terra Range: soo koobidda daaqa hadda lama heli karo. Mar kale isku day.",
    },
    "om": {
        "menu": "Terra Range: ganda filatame: {label}. JIJJIRAMA cuunfaa dheeraaf, BAKKA jijjiiruuf, ykn TARTIIBA ergaa.",
        "ward_required": "Terra Range: cuunfaa dheeraa gaafachuu dura ganda filadhaa. BAKKA ergaa.",
        "locations_unavailable": "Terra Range: filannoon naannoo yeroo ammaa hin jiru. Booda irra deebi'aa yaalaa.",
        "summary_unavailable": "Terra Range: cuunfaan dheeraa yeroo ammaa hin jiru. Booda irra deebi'aa yaalaa.",
    },
}


def _whatsapp_text(language, key):
    return (_WHATSAPP_TEXT.get(language) or _WHATSAPP_TEXT["en"])[key]


def render_whatsapp_menu(language, label):
    return (
        f"{_whatsapp_text(language, 'menu').format(label=label)}\n\n"
        f"{_whatsapp_command_guide(language)}"
    )


def render_whatsapp_ward_required(language):
    return _whatsapp_text(language, "ward_required")


def render_whatsapp_locations_unavailable(language):
    return _whatsapp_text(language, "locations_unavailable")


def render_whatsapp_summary_unavailable(language):
    return _whatsapp_text(language, "summary_unavailable")


_WHATSAPP_STATUS_TEXT = {
    "en": {
        "missing": "Terra Range status: we do not have your location yet. Reply LOCATION to set it.",
        "unavailable": "Terra Range status: ward {ward} is available, but the indicator data is temporarily unavailable.",
        "no_recent": "Terra Range status: no recent data is available for ward {ward}. Please check again later.",
        "report": (
            "Terra Range status: Ward {ward} is {status}. Latest {indicator} is {current:.1f}, "
            "{direction} {delta:.1f} from the previous period. Please review grazing and water conditions in the field this week."
        ),
    },
    "sw": {
        "missing": "Hali ya Terra Range: bado hatuna eneo lako. Jibu ENEO kulichagua.",
        "unavailable": "Hali ya Terra Range: wadi {ward} inapatikana, lakini data ya viashiria haipatikani kwa sasa.",
        "no_recent": "Hali ya Terra Range: hakuna data ya hivi karibuni ya wadi {ward}. Tafadhali angalia tena baadaye.",
        "report": "Hali ya Terra Range: wadi {ward} iko {status}. {indicator} ya mwisho ni {current:.1f}, {direction} kwa {delta:.1f} kutoka kipindi kilichopita. Tafadhali kagua hali ya malisho na maji.",
    },
    "ar": {
        "missing": "حالة Terra Range: لا نعرف منطقتك بعد. أرسل موقع لاختيارها.",
        "unavailable": "حالة Terra Range: الحي {ward} متاح، لكن بيانات المؤشرات غير متاحة مؤقتًا.",
        "no_recent": "حالة Terra Range: لا توجد بيانات حديثة للحي {ward}. يرجى المحاولة لاحقًا.",
        "report": "حالة Terra Range: حالة الحي {ward} {status}. آخر قيمة {indicator} هي {current:.1f}، وهي {direction} بمقدار {delta:.1f} عن الفترة السابقة. يرجى التحقق ميدانيًا من المراعي والمياه.",
    },
    "am": {
        "missing": "የTerra Range ሁኔታ: አካባቢዎን ገና አላወቅንም። አካባቢ ብለው ይላኩ።",
        "unavailable": "የTerra Range ሁኔታ: {ward} ወረዳ አለ፣ ግን የመለኪያ መረጃ ለጊዜው አይገኝም።",
        "no_recent": "የTerra Range ሁኔታ: ለ{ward} ወረዳ የቅርብ ጊዜ መረጃ የለም። ቆይተው ይሞክሩ።",
        "report": "የTerra Range ሁኔታ: {ward} ወረዳ {status} ነው። የመጨረሻው {indicator} {current:.1f} ነው፤ ከቀዳሚው ጊዜ {delta:.1f} {direction} ነው። የግጦሽና የውሃ ሁኔታን በመስክ ያረጋግጡ።",
    },
    "so": {
        "missing": "Xaaladda Terra Range: weli ma hayno deegaankaaga. GOOBTA u dir si aad u doorato.",
        "unavailable": "Xaaladda Terra Range: waaxda {ward} way jirtaa, balse xogta cabbirku hadda ma shaqaynayso.",
        "no_recent": "Xaaladda Terra Range: xog cusub lagama hayo waaxda {ward}. Mar kale isku day.",
        "report": "Xaaladda Terra Range: waaxda {ward} waa {status}. {indicator} kii ugu dambeeyey waa {current:.1f}, {direction} {delta:.1f marka loo eego xilligii hore. Fadlan hubi xaaladda daaqa iyo biyaha.",
    },
    "om": {
        "missing": "Haala Terra Range: naannoo keessan amma hin qabnu. BAKKA ergaa.",
        "unavailable": "Haala Terra Range: gandi {ward} jira, garuu odeeffannoon agarsiistotaa yeroo ammaa hin jiru.",
        "no_recent": "Haala Terra Range: ganda {ward} irraa odeeffannoo haaraa hin jiru. Booda irra deebi'aa yaalaa.",
        "report": "Haala Terra Range: gandi {ward} {status} dha. {indicator} dhumaa {current:.1f} dha; yeroo darbe irraa {delta:.1f} {direction}. Haala dheeraa fi bishaanii dirree irratti mirkaneessaa.",
    },
}

_WHATSAPP_STATUS_LABELS = {
    "en": {"healthy": "Healthy", "stressed": "Stressed", "critical": "Critical", "up": "up", "down": "down"},
    "sw": {"healthy": "nzuri", "stressed": "yenye changamoto", "critical": "hatari", "up": "juu", "down": "chini"},
    "ar": {"healthy": "جيدة", "stressed": "متأثرة", "critical": "حرجة", "up": "مرتفعة", "down": "منخفضة"},
    "am": {"healthy": "ጥሩ", "stressed": "ተጎድቷል", "critical": "አስጊ", "up": "ከፍ ያለ", "down": "ዝቅ ያለ"},
    "so": {"healthy": "wanaagsan", "stressed": "dhibban", "critical": "halis ah", "up": "kor", "down": "hoos"},
    "om": {"healthy": "gaarii", "stressed": "rakkoo qabu", "critical": "balaa", "up": "ol", "down": "gad"},
}


def render_whatsapp_status_report(
    language, *, ward="", state="", indicator="", current=0, direction="up", delta=0
):
    texts = _WHATSAPP_STATUS_TEXT.get(language) or _WHATSAPP_STATUS_TEXT["en"]
    if state == "missing":
        return texts["missing"]
    if state == "unavailable":
        return texts["unavailable"].format(ward=ward)
    if state == "no_recent":
        return texts["no_recent"].format(ward=ward)
    labels = _WHATSAPP_STATUS_LABELS.get(language) or _WHATSAPP_STATUS_LABELS["en"]
    return texts["report"].format(
        ward=ward,
        status=labels[state],
        indicator=indicator,
        current=current,
        direction=labels[direction],
        delta=delta,
    )
