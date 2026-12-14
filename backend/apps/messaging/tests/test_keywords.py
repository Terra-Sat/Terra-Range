import pytest

from apps.messaging.core.keywords import Intent, parse_intent


@pytest.mark.parametrize(
    "text,expected",
    [
        ("JOIN", Intent.JOIN), ("  join  ", Intent.JOIN), ("Jiunge", Intent.JOIN),
        ("YES", Intent.CONFIRM), ("yes.", Intent.CONFIRM), ("Ndiyo!", Intent.CONFIRM),
        ("STOP", Intent.STOP), ("stop", Intent.STOP), ("Stop!!", Intent.STOP),
        ("  S T O P", Intent.UNKNOWN), ("STOP ALL", Intent.STOP), ("stop please", Intent.STOP),
        ("ACHA", Intent.STOP), ("acha.", Intent.STOP),
        ("HELP", Intent.HELP), ("Msaada", Intent.HELP),
        ("STATUS", Intent.STATUS), ("status!", Intent.STATUS),
        ("MENU", Intent.MENU), ("Menyu", Intent.MENU),
        ("TREND", Intent.TREND), ("pasture", Intent.TREND), ("malisho", Intent.TREND),
        ("CHANGE WARD", Intent.LOCATION), ("change location", Intent.LOCATION),
        ("", Intent.UNKNOWN), ("hello", Intent.UNKNOWN), ("yes please join", Intent.UNKNOWN),
        (None, Intent.UNKNOWN), (123, Intent.UNKNOWN),
    ],
)
def test_parse_intent(text, expected):
    assert parse_intent(text) == expected


def test_nbsp_and_tabs_are_whitespace():
    assert parse_intent("\u00a0STOP\t") == Intent.STOP


@pytest.mark.parametrize(
    "text,expected",
    [
        ("نعم", Intent.CONFIRM),
        ("አዎ", Intent.CONFIRM),
        ("إيقاف", Intent.STOP),
        ("አቁም", Intent.STOP),
        ("LANGUAGE", Intent.LANGUAGE),
        ("ቋንቋ", Intent.LANGUAGE),
        ("LUQAD", Intent.LANGUAGE),
        ("AFAAN", Intent.LANGUAGE),
        ("ISBEDDEL", Intent.TREND),
        ("DHAABI", Intent.STOP),
    ],
)
def test_whatsapp_intents_include_selected_languages(text, expected):
    assert parse_intent(text, channel="whatsapp") == expected


def test_non_whatsapp_intents_do_not_expand_when_new_languages_are_added():
    assert parse_intent("نعم") == Intent.UNKNOWN
    assert parse_intent("LANGUAGE") == Intent.UNKNOWN
