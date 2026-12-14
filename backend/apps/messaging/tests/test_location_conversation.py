"""The whole SMS journey through the same handler the webhook uses: JOIN, YES, then the location questions."""
import itertools

import pytest

from apps.messaging import sending
from apps.messaging.enums import Channel, ConsentStatus, DeliveryStatus, MessageClass, Purpose
from apps.messaging.inbound import handle_delivery_report, handle_inbound_sms
from apps.messaging.messages import render
from apps.messaging.models import Consent, ConsentEvent, OutboundLog, Recipient
from apps.messaging.providers.base import InboundMessage, StatusEvent
from apps.messaging.providers.fake import FakeSmsProvider
from apps.messaging.registration import register_recipient

pytestmark = pytest.mark.django_db

PHONE = "+254712345678"
_ids = itertools.count(1)


def say(text, phone=PHONE, **kwargs):
    message = InboundMessage(provider_event_id=f"evt-{next(_ids)}", sender=phone, text=text, occurred_at=None)
    return handle_inbound_sms(message, **kwargs)


def last_body():
    return FakeSmsProvider.outbox[-1].body


def person(phone=PHONE):
    return Recipient.objects.get(phone=phone)


def join_and_confirm():
    say("JOIN")
    say("YES")


def test_join_then_yes_sends_welcome_then_the_first_location_question(tree):
    say("JOIN")
    assert len(FakeSmsProvider.outbox) == 1  # the consent prompt only: no question before consent
    say("YES")
    assert len(FakeSmsProvider.outbox) == 3  # + welcome + first question
    assert "which county" in last_body() and "1. Marsabit" in last_body()
    assert person().awaiting_location is True
    assert Consent.objects.get(recipient=person(), channel=Channel.SMS).status == ConsentStatus.ACTIVE


def test_answering_the_questions_registers_the_ward(tree):
    join_and_confirm()
    say("1")
    say("1")
    say("sololo")
    assert "registered for Sololo, Moyale, Marsabit" in last_body()
    assert "TREND=summary" in last_body()
    recipient = person()
    assert recipient.ward_code == "W-SOLOLO" and recipient.location == tree["sololo"]
    assert recipient.awaiting_location is False


def test_location_messages_are_logged_as_transactional_with_their_own_purposes(tree):
    join_and_confirm()
    say("2")
    purposes = set(OutboundLog.objects.values_list("purpose", flat=True))
    assert Purpose.LOCATION_PROMPT in purposes
    assert set(OutboundLog.objects.filter(purpose=Purpose.LOCATION_PROMPT).values_list("message_class", flat=True)) == {MessageClass.TRANSACTIONAL}


def test_sms_trend_returns_the_selected_wards_summary_for_each_request(tree, monkeypatch):
    recipient = Recipient.objects.create(phone=PHONE, location=tree["dukana"], ward_code=tree["dukana"].code)
    join_and_confirm()

    def summary_reply(selected_recipient):
        assert selected_recipient.ward_code == "W-DUKANA"
        return "Pasture trend summary for Dukana."

    monkeypatch.setattr(
        "apps.messaging.inbound._pasture_trend_reply",
        lambda selected_recipient, channel=Channel.SMS: summary_reply(selected_recipient),
    )
    sent_before_requests = len(FakeSmsProvider.outbox)

    say("TREND")
    say("TREND")

    assert FakeSmsProvider.outbox[-2].body == "Pasture trend summary for Dukana."
    assert FakeSmsProvider.outbox[-1].body == "Pasture trend summary for Dukana."
    assert len(FakeSmsProvider.outbox) == sent_before_requests + 2
    trend_logs = OutboundLog.objects.filter(recipient=recipient, reference__startswith="pasture-trend:")
    assert trend_logs.count() == 2
    assert set(trend_logs.values_list("message_class", flat=True)) == {MessageClass.ADVISORY}
    assert set(trend_logs.values_list("purpose", flat=True)) == {Purpose.ADVISORY}
    assert Consent.objects.get(recipient=recipient, channel=Channel.SMS).status == ConsentStatus.ACTIVE


def test_sms_trend_without_active_consent_does_not_build_or_send_the_summary(tree, monkeypatch):
    recipient = Recipient.objects.create(phone=PHONE, location=tree["dukana"], ward_code=tree["dukana"].code)
    monkeypatch.setattr(
        "apps.messaging.inbound._pasture_trend_reply",
        lambda selected_recipient: pytest.fail("summary must not be built without active SMS consent"),
    )

    say("TREND")

    assert not Consent.objects.filter(recipient=recipient, channel=Channel.SMS).exists()
    assert not OutboundLog.objects.filter(reference__startswith="pasture-trend:").exists()
    assert OutboundLog.objects.filter(
        recipient=recipient, message_class=MessageClass.TRANSACTIONAL, purpose=Purpose.HELP
    ).exists()


def test_sms_trend_after_stop_does_not_bypass_the_advisory_gate(tree, monkeypatch):
    recipient = Recipient.objects.create(phone=PHONE, location=tree["dukana"], ward_code=tree["dukana"].code)
    join_and_confirm()
    say("STOP")
    monkeypatch.setattr(
        "apps.messaging.inbound._pasture_trend_reply",
        lambda selected_recipient: "This requested summary is not sent after opt-out.",
    )

    say("TREND")

    assert Consent.objects.get(recipient=recipient, channel=Channel.SMS).status == ConsentStatus.WITHDRAWN
    assert not OutboundLog.objects.filter(reference__startswith="pasture-trend:").exists()


def test_replies_before_consent_are_ignored(tree):
    say("JOIN")
    sent = len(FakeSmsProvider.outbox)
    say("1")
    recipient = person()
    assert recipient.location is None and recipient.awaiting_location is False
    assert len(FakeSmsProvider.outbox) == sent  # no reply to a stray number


def test_a_duplicate_answer_is_processed_once(tree):
    join_and_confirm()
    message = InboundMessage(provider_event_id="same-id", sender=PHONE, text="1", occurred_at=None)
    first = handle_inbound_sms(message)
    sent = len(FakeSmsProvider.outbox)
    second = handle_inbound_sms(message)
    assert second.duplicate is True and first.duplicate is False
    assert len(FakeSmsProvider.outbox) == sent
    assert person().location_cursor == tree["marsabit"]  # moved one level, not two


def test_stop_mid_conversation_ends_it_and_numbers_afterwards_do_nothing(tree):
    join_and_confirm()
    say("1")
    say("STOP")
    recipient = person()
    assert recipient.awaiting_location is False and recipient.location_cursor is None
    assert Consent.objects.get(recipient=recipient, channel=Channel.SMS).status == ConsentStatus.WITHDRAWN
    sent = len(FakeSmsProvider.outbox)
    say("1")
    assert person().location is None and len(FakeSmsProvider.outbox) == sent


def test_saying_yes_again_mid_conversation_repeats_the_question_without_a_new_consent_event(tree):
    join_and_confirm()
    events = ConsentEvent.objects.count()
    say("YES")
    assert "which county" in last_body()
    assert ConsentEvent.objects.count() == events


def test_location_keyword_restarts_the_questions_and_keeps_the_old_answer_until_replaced(tree):
    join_and_confirm()
    say("1")
    say("0")
    assert person().location == tree["marsabit"]
    say("LOCATION")
    assert "which county" in last_body() and person().awaiting_location is True
    assert person().location == tree["marsabit"]
    say("2")
    say("1")
    say("1")
    assert person().location == tree["kanam"]


def test_location_keyword_without_consent_gets_help_not_questions(tree):
    say("JOIN")
    say("LOCATION")
    assert person().awaiting_location is False
    assert "which county" not in last_body()


def test_location_keyword_from_an_unknown_number_gets_no_reply(tree):
    say("LOCATION", phone="+254799000111")
    assert FakeSmsProvider.outbox == []


def test_swahili_keyword_works(tree):
    join_and_confirm()
    say("1")
    say("0")
    say("ENEO")
    assert person().awaiting_location is True


def test_a_recipient_registered_with_a_ward_is_not_asked_again(tree):
    register_recipient(phone="0712345678", ward_code="W-DUKANA")
    say("YES")
    recipient = person()
    assert recipient.location == tree["dukana"] and recipient.awaiting_location is False
    assert all("which" not in m.body for m in FakeSmsProvider.outbox)


def test_no_questions_when_no_locations_are_loaded(db):
    join_and_confirm()
    assert person().awaiting_location is False
    assert len(FakeSmsProvider.outbox) == 2  # consent prompt and welcome


def test_status_before_a_location_is_set_points_to_the_location_keyword(tree):
    join_and_confirm()
    say("STATUS")
    assert "Reply LOCATION" in last_body()


def test_typing_a_location_name_starts_or_resumes_the_location_flow(tree):
    join_and_confirm()
    say("STATUS")
    assert "Reply LOCATION" in last_body()

    say("North Horr")
    assert person().awaiting_location is True
    assert person().location_cursor == tree["northhorr"]
    assert "which ward" in last_body()

    say("1")
    assert person().location == tree["dukana"]
    assert "registered for Dukana, North Horr, Marsabit" in last_body()


def test_withdrawn_person_who_joins_again_keeps_their_location_and_is_not_asked(tree):
    join_and_confirm()
    say("1")
    say("0")
    say("STOP")
    say("JOIN")
    say("YES")
    assert person().location == tree["marsabit"]
    assert person().awaiting_location is False


# --- channel isolation (consent must never cross channels) ---

@pytest.fixture
def whatsapp(monkeypatch):
    monkeypatch.setattr(sending, "get_whatsapp_provider", lambda: FakeSmsProvider())


def test_whatsapp_service_replies_name_whatsapp_channel(whatsapp, tree):
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    language_prompt = last_body()
    say("1", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    consent_prompt = last_body()
    say("YES", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    welcome = last_body()
    say("HELP", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    help_reply = last_body()
    say("STOP", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    stop_confirmation = last_body()

    assert all("WhatsApp" in body for body in (consent_prompt, welcome, help_reply))
    assert "*1.* English" in language_prompt and "*6.* Afaan Oromoo" in language_prompt
    assert all("SMS" not in body for body in (consent_prompt, welcome, help_reply, stop_confirmation))
    assert "unsubscribed from WhatsApp alerts" in stop_confirmation


def test_a_whatsapp_yes_grants_whatsapp_consent_only(whatsapp, tree):
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    assert len(FakeSmsProvider.outbox) == 1
    say("1", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("YES", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    recipient = person()
    statuses = {c.channel: c.status for c in Consent.objects.filter(recipient=recipient)}
    assert statuses == {Channel.WHATSAPP: ConsentStatus.ACTIVE}  # no SMS consent was created or granted
    assert set(OutboundLog.objects.values_list("provider", flat=True)) == {"fake"}
    assert "subscribed to pasture and water alerts on WhatsApp" in last_body()
    assert "which county" in last_body()
    assert "Select by replying with its number" in last_body()
    assert "*1.* Marsabit" in last_body()
    assert "*Terra Range: which county are you in?" in last_body()
    assert all(
        command in last_body()
        for command in ("MENU", "TREND", "LOCATION", "STATUS", "HELP", "STOP", "MORE", "BACK")
    )
    assert len(FakeSmsProvider.outbox) == 3


def test_whatsapp_language_selection_is_channel_specific_and_reopenable(whatsapp, tree):
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("3", channel=Channel.WHATSAPP, provider="meta_whatsapp")

    recipient = person()
    assert recipient.whatsapp_language == "ar"
    assert recipient.language == "en"
    assert "أرسل *نعم*" in last_body()

    say("نعم", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    assert "المحافظة" in last_body()

    say("LANGUAGE", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    assert "*4.* አማርኛ" in last_body()
    say("4", channel=Channel.WHATSAPP, provider="meta_whatsapp")

    recipient.refresh_from_db()
    assert recipient.whatsapp_language == "am"
    assert recipient.language == "en"
    assert "ቋንቋ ተቀይሯል" in FakeSmsProvider.outbox[-2].body
    assert "ካውንቲ" in last_body()


@pytest.mark.parametrize(
    "language,marker",
    [
        ("en", "*Commands*"),
        ("sw", "*Amri*"),
        ("ar", "الأوامر"),
        ("am", "ትዕዛዞች"),
        ("so", "*Amarrada*"),
        ("om", "*Ajajoota*"),
    ],
)
def test_whatsapp_help_is_localized_for_each_supported_language(language, marker):
    assert marker in render(Purpose.HELP, language, channel=Channel.WHATSAPP)


@pytest.mark.parametrize(
    "number,language,marker",
    [("5", "so", "Ku jawaab *HAA*"), ("6", "om", "*EEYYEE* jedhaa deebisaa")],
)
def test_whatsapp_language_selector_supports_somali_and_oromo(
    whatsapp, number, language, marker
):
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say(number, channel=Channel.WHATSAPP, provider="meta_whatsapp")

    assert person().whatsapp_language == language
    assert marker in last_body()


def test_whatsapp_join_prompt_previews_the_next_step_and_help_lists_commands(whatsapp, tree):
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    assert "*1.* English" in last_body()

    say("1", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    assert "After confirming" in last_body()

    say("YES", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("HELP", channel=Channel.WHATSAPP, provider="meta_whatsapp")

    assert all(
        command in last_body()
        for command in ("MENU", "TREND", "LOCATION", "STATUS", "HELP", "STOP", "JOIN", "YES", "MORE", "BACK")
    )


def test_whatsapp_yes_explains_when_location_options_are_not_loaded(whatsapp, db):
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("1", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("YES", channel=Channel.WHATSAPP, provider="meta_whatsapp")

    assert person().awaiting_location is False
    assert "subscribed to pasture and water alerts on WhatsApp" in last_body()
    assert "ward selection is temporarily unavailable" in last_body()


def test_whatsapp_location_selection_finishes_with_ward_menu(whatsapp, tree):
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("YES", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("1", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("1", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("sololo", channel=Channel.WHATSAPP, provider="meta_whatsapp")

    assert person().location == tree["sololo"]
    assert person().ward_code == "W-SOLOLO"
    assert "*Your selected ward*" in last_body()
    assert "Sololo, Moyale, Marsabit" in last_body()
    assert "TREND" in last_body() and "LOCATION" in last_body()


def test_whatsapp_menu_and_trend_require_a_saved_ward(whatsapp, tree):
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("YES", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    assert person().awaiting_location is True

    say("TREND", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    assert person().awaiting_location is True
    assert "which county" in last_body()
    assert "not available yet" not in last_body()


def test_whatsapp_trend_command_builds_reply_for_the_saved_ward(whatsapp, tree, monkeypatch):
    recipient = Recipient.objects.create(phone=PHONE)
    recipient.location = tree["dukana"]
    recipient.ward_code = tree["dukana"].code
    recipient.save(update_fields=["location", "ward_code"])
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("YES", channel=Channel.WHATSAPP, provider="meta_whatsapp")

    def summary_reply(selected_recipient):
        assert selected_recipient.ward_code == "W-DUKANA"
        return "Pasture trend summary for Dukana."

    monkeypatch.setattr(
        "apps.messaging.inbound._pasture_trend_reply",
        lambda selected_recipient, channel=Channel.SMS: summary_reply(selected_recipient),
    )
    say("MENU", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    assert "*Your selected ward*" in last_body()
    assert "Dukana, North Horr, Marsabit" in last_body()
    assert "TREND" in last_body()

    say("TREND", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    assert last_body() == "Pasture trend summary for Dukana."
    assert person().location == tree["dukana"]
    trend_log = OutboundLog.objects.get(reference="pasture-trend")
    assert trend_log.message_class == MessageClass.ADVISORY
    assert trend_log.purpose == Purpose.ADVISORY
    assert Consent.objects.get(recipient=person(), channel=Channel.WHATSAPP).status == ConsentStatus.ACTIVE


def test_whatsapp_trend_without_consent_does_not_grant_consent_or_send_a_summary(whatsapp, tree, monkeypatch):
    recipient = Recipient.objects.create(phone=PHONE, location=tree["dukana"], ward_code=tree["dukana"].code)
    monkeypatch.setattr(
        "apps.messaging.inbound._pasture_trend_reply",
        lambda selected_recipient: pytest.fail("summary must not be built without active WhatsApp consent"),
    )

    say("TREND", channel=Channel.WHATSAPP, provider="meta_whatsapp")

    assert not Consent.objects.filter(recipient=recipient, channel=Channel.WHATSAPP).exists()
    assert not OutboundLog.objects.filter(reference="pasture-trend").exists()
    assert OutboundLog.objects.filter(
        recipient=recipient, message_class=MessageClass.TRANSACTIONAL, purpose=Purpose.HELP
    ).exists()


def test_whatsapp_trend_after_stop_does_not_bypass_the_advisory_gate(whatsapp, tree, monkeypatch):
    recipient = Recipient.objects.create(phone=PHONE, location=tree["dukana"], ward_code=tree["dukana"].code)
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("YES", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("STOP", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    monkeypatch.setattr(
        "apps.messaging.inbound._pasture_trend_reply",
        lambda selected_recipient: "This requested summary is not sent after opt-out.",
    )

    say("TREND", channel=Channel.WHATSAPP, provider="meta_whatsapp")

    consent = Consent.objects.get(recipient=recipient, channel=Channel.WHATSAPP)
    assert consent.status == ConsentStatus.WITHDRAWN
    assert not OutboundLog.objects.filter(reference="pasture-trend").exists()


def test_whatsapp_rejects_an_area_above_ward_for_pasture_menu(whatsapp, tree):
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("YES", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("1", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("0", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    assert person().location == tree["marsabit"]

    say("TREND", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    assert person().awaiting_location is True
    assert "which county" in last_body()


def test_whatsapp_change_ward_restarts_location_selection(whatsapp, tree):
    recipient = Recipient.objects.create(phone=PHONE)
    recipient.location = tree["dukana"]
    recipient.ward_code = tree["dukana"].code
    recipient.save(update_fields=["location", "ward_code"])
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("YES", channel=Channel.WHATSAPP, provider="meta_whatsapp")

    say("CHANGE WARD", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    assert person().awaiting_location is True
    assert person().location == tree["dukana"]
    assert "which county" in last_body()


def test_whatsapp_change_ward_saves_the_new_ward_and_updates_menu(whatsapp, tree):
    recipient = Recipient.objects.create(phone=PHONE)
    recipient.location = tree["dukana"]
    recipient.ward_code = tree["dukana"].code
    recipient.save(update_fields=["location", "ward_code"])
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("YES", channel=Channel.WHATSAPP, provider="meta_whatsapp")

    say("CHANGE WARD", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("1", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("1", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("2", channel=Channel.WHATSAPP, provider="meta_whatsapp")

    recipient.refresh_from_db()
    assert recipient.location == tree["sololo"]
    assert recipient.ward_code == tree["sololo"].code
    assert "*Your selected ward*" in last_body()
    assert "Sololo, Moyale, Marsabit" in last_body()


def test_duplicate_whatsapp_menu_event_does_not_send_twice(whatsapp, tree):
    recipient = Recipient.objects.create(phone=PHONE)
    recipient.location = tree["dukana"]
    recipient.ward_code = tree["dukana"].code
    recipient.save(update_fields=["location", "ward_code"])
    say("JOIN", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    say("YES", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    message = InboundMessage(provider_event_id="duplicate-menu", sender=PHONE, text="MENU", occurred_at=None)

    first = handle_inbound_sms(message, channel=Channel.WHATSAPP, provider="meta_whatsapp")
    sent = len(FakeSmsProvider.outbox)
    second = handle_inbound_sms(message, channel=Channel.WHATSAPP, provider="meta_whatsapp")

    assert first.duplicate is False and second.duplicate is True
    assert len(FakeSmsProvider.outbox) == sent


def test_whatsapp_stop_does_not_withdraw_sms_consent(whatsapp, tree):
    join_and_confirm()  # SMS consent active
    say("STOP", channel=Channel.WHATSAPP, provider="meta_whatsapp")
    sms = Consent.objects.get(recipient=person(), channel=Channel.SMS)
    assert sms.status == ConsentStatus.ACTIVE


def test_same_event_id_on_two_providers_is_not_treated_as_a_duplicate(whatsapp, tree):
    msg = InboundMessage(provider_event_id="shared-id", sender=PHONE, text="JOIN", occurred_at=None)
    assert handle_inbound_sms(msg).duplicate is False
    assert handle_inbound_sms(msg, channel=Channel.WHATSAPP, provider="meta_whatsapp").duplicate is False


def test_whatsapp_delivery_reports_match_whatsapp_messages():
    OutboundLog.objects.create(
        provider="meta_whatsapp", message_class=MessageClass.ADVISORY, purpose=Purpose.ADVISORY,
        provider_message_id="wamid.1", status=DeliveryStatus.SENT,
    )
    result = handle_delivery_report(StatusEvent("wamid.1", DeliveryStatus.DELIVERED.value), provider="meta_whatsapp")
    assert result.outcome == "applied"
    assert OutboundLog.objects.get(provider_message_id="wamid.1").status == DeliveryStatus.DELIVERED
    # and an SMS report cannot touch a WhatsApp message
    other = handle_delivery_report(StatusEvent("wamid.1", DeliveryStatus.FAILED.value))
    assert other.outcome == "unknown_message"
