"""Fixed service replies. Keep SMS texts GSM-7 safe (plain ASCII) and short.

Swahili texts are drafts and need review by a native speaker.
"""

from apps.messaging.enums import Channel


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
        "en": "Terra Range: reply YES to get pasture and water alerts on WhatsApp. Reply STOP anytime to opt out, HELP for help.",
        "sw": "Terra Range: jibu NDIYO kupokea tahadhari za malisho na maji kupitia WhatsApp. Jibu ACHA wakati wowote kujiondoa, MSAADA kwa usaidizi.",
    },
    "welcome": {
        "en": "Terra Range: you are subscribed to pasture and water alerts on WhatsApp. Reply HELP for help or STOP to opt out.",
        "sw": "Terra Range: umejiandikisha kupokea tahadhari za malisho na maji kupitia WhatsApp. Jibu MSAADA kwa usaidizi au ACHA kujiondoa.",
    },
    "stop_confirmation": {
        "en": "Terra Range: you are unsubscribed from WhatsApp alerts and will get no more alerts on WhatsApp. Reply JOIN to subscribe again.",
        "sw": "Terra Range: umejiondoa kwenye tahadhari za WhatsApp na hutapokea tahadhari zaidi kupitia WhatsApp. Jibu JIUNGE kujiandikisha tena.",
    },
    "help": {
        "en": "Terra Range sends pasture and water alerts on WhatsApp. Reply JOIN to subscribe, YES to confirm, STOP to opt out.",
        "sw": "Terra Range hutuma tahadhari za malisho na maji kupitia WhatsApp. Jibu JIUNGE kujiandikisha, NDIYO kuthibitisha, ACHA kujiondoa.",
    },
}


def render(purpose, language="en", *, channel=Channel.SMS):
    templates = WHATSAPP_TEMPLATES if channel == Channel.WHATSAPP else TEMPLATES
    options = templates[str(purpose)]
    return options.get(language) or options["en"]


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
        "more": "ZAIDI kwa chaguo zaidi",
        "back": "NYUMA kurudi nyuma",
        "unlisted": "0 ikiwa {name} ndio eneo la karibu zaidi",
        "sorry": "Samahani, hatukuelewa.",
        "saved": "Terra Range: asante. Umesajiliwa kwa {label}. TREND=muhtasari; HALI=sasa; ENEO=badili; ACHA=acha SMS.",
    },
}


def _text(language):
    return _LOCATION_TEXT.get(language) or _LOCATION_TEXT["en"]


def render_location_prompt(language, *, level, options, more=False, back=False, unlisted_name="", sorry=False):
    """The numbered question for one page of options. ``options`` is a list of display names."""
    t = _text(language)
    lines = [t["ask"].format(level=level.replace("_", " "))]
    lines += [f"{number}. {name}" for number, name in enumerate(options, start=1)]
    footer = []
    if more:
        footer.append(t["more"])
    if back:
        footer.append(t["back"])
    if unlisted_name:
        footer.append(t["unlisted"].format(name=unlisted_name))
    if footer:
        lines.append("Reply " + "; ".join(footer) + ".")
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
}


def _whatsapp_text(language, key):
    return (_WHATSAPP_TEXT.get(language) or _WHATSAPP_TEXT["en"])[key]


def render_whatsapp_menu(language, label):
    return _whatsapp_text(language, "menu").format(label=label)


def render_whatsapp_ward_required(language):
    return _whatsapp_text(language, "ward_required")


def render_whatsapp_locations_unavailable(language):
    return _whatsapp_text(language, "locations_unavailable")


def render_whatsapp_summary_unavailable(language):
    return _whatsapp_text(language, "summary_unavailable")
