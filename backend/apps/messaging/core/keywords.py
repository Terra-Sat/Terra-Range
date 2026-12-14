"""Turn an inbound SMS or WhatsApp text into a supported intent."""
import re
from enum import Enum


class Intent(str, Enum):
    JOIN = "join"
    CONFIRM = "confirm"
    STOP = "stop"
    HELP = "help"
    LANGUAGE = "language"
    STATUS = "status"
    LOCATION = "location"
    MENU = "menu"
    TREND = "trend"
    UNKNOWN = "unknown"


# English and Swahili keywords used on both channels.
KEYWORDS = {
    Intent.JOIN: {"JOIN", "JIUNGE"},
    Intent.CONFIRM: {"YES", "NDIYO"},
    Intent.STOP: {"STOP", "ACHA"},
    Intent.HELP: {"HELP", "MSAADA"},
    Intent.STATUS: {"STATUS", "HALI"},
    Intent.LOCATION: {"LOCATION", "ENEO", "CHANGE WARD", "CHANGE LOCATION"},
    Intent.MENU: {"MENU", "MENYU"},
    Intent.TREND: {"TREND", "PASTURE", "MALISHO"},
}

WHATSAPP_KEYWORDS = {
    Intent.JOIN: {"انضم", "انضمام", "ይመዝገቡ", "IS DIIWAANGELI", "GALMAAI"},
    Intent.CONFIRM: {"نعم", "አዎ", "HAA", "EEYYEE"},
    Intent.STOP: {"إيقاف", "توقف", "አቁም", "JOOJI", "DHAABI"},
    Intent.HELP: {"مساعدة", "እርዳታ", "CAAWIMAAD", "GARGAARSA"},
    Intent.LANGUAGE: {"LANGUAGE", "LANG", "LUGHA", "لغة", "ቋንቋ", "LUQAD", "AFAAN"},
    Intent.STATUS: {"حالة", "ሁኔታ", "XAALAD", "HAALA"},
    Intent.LOCATION: {"موقع", "አካባቢ", "GOOBTA", "BAKKA"},
    Intent.MENU: {"قائمة", "ምናሌ", "LIIS", "TARTIIBA"},
    Intent.TREND: {"اتجاه", "አዝማሚያ", "ISBEDDEL", "JIJJIRAMA"},
}

# Words that only mean something while a person is answering the location question.
NEXT_PAGE_WORDS = {"MORE", "ZAIDI"}
BACK_WORDS = {"BACK", "NYUMA"}
WHATSAPP_NEXT_PAGE_WORDS = {
    "ar": {"المزيد"},
    "am": {"ተጨማሪ"},
    "so": {"BADAN"},
    "om": {"DABALATA"},
}
WHATSAPP_BACK_WORDS = {
    "ar": {"رجوع"},
    "am": {"ተመለስ"},
    "so": {"DIB U NOQO"},
    "om": {"DEEBI I"},
}

_PUNCTUATION = re.compile(r"[^\w\s]", re.UNICODE)


def normalise_text(text):
    """Uppercase, replace punctuation with spaces, collapse whitespace."""
    if not isinstance(text, str):
        return ""
    return " ".join(_PUNCTUATION.sub(" ", text).upper().split())


def is_next_page_word(text, language):
    return text in NEXT_PAGE_WORDS | WHATSAPP_NEXT_PAGE_WORDS.get(language, set())


def is_back_word(text, language):
    return text in BACK_WORDS | WHATSAPP_BACK_WORDS.get(language, set())


def parse_intent(text, *, channel="sms"):
    normalised = normalise_text(text)
    if not normalised:
        return Intent.UNKNOWN
    keywords = KEYWORDS
    if channel == "whatsapp":
        keywords = {
            intent: words | WHATSAPP_KEYWORDS.get(intent, set())
            for intent, words in KEYWORDS.items()
        }
        keywords[Intent.LANGUAGE] = WHATSAPP_KEYWORDS[Intent.LANGUAGE]
    # Opt-out is deliberately forgiving: "STOP", "stop!", "STOP ALL", "stop please".
    stop_words = KEYWORDS[Intent.STOP] | (
        WHATSAPP_KEYWORDS[Intent.STOP] if channel == "whatsapp" else set()
    )
    if normalised.split()[0] in stop_words:
        return Intent.STOP
    for intent, words in keywords.items():
        if normalised in words:
            return intent
    return Intent.UNKNOWN
