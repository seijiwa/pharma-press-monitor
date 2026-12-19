import json
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

from pharma46 import delivery, delivery_request
from pharma46.engine import ORDER


DAY = "2026-12-02"
NOW = datetime(2026, 12, 2, 5, 21, tzinfo=delivery.JST)


def event(now=NOW, command=None, issue=48, login="seijiwa", association="OWNER"):
    return {"action": "created", "repository": {"full_name": delivery_request.REPO},
            "issue": {"number": issue}, "comment": {"user": {"login": login},
            "author_association": association, "created_at": now.isoformat(),
            "body": command or "/pharma46-deliver "+DAY}}


def test_authorization_exact_owner_date_window():
    assert delivery_request.authorize(event(), NOW) == "deliver"
    for e in (event(issue=32), event(login="other"), event(association="MEMBER"),
              event(command="/pharma46-deliver 2026-12-01"),
              event(command="/pharma46-deliver "+DAY+"\nextra"),
              event(now=NOW-timedelta(minutes=11)), event(now=NOW+timedelta(seconds=1))):
        assert delivery_request.authorize(e, NOW) is None
    for at in (NOW.replace(hour=4, minute=21), NOW.replace(minute=19), NOW.replace(minute=45)):
        assert delivery_request.authorize(event(at), at) is None
    for at in (NOW.replace(minute=20), NOW.replace(minute=44, second=59)):
        assert delivery_request.authorize(event(at), at) == "deliver"
    assert delivery_request.authorize(event(), NOW.replace(tzinfo=None)) is None
    assert delivery_request.authorize(event(command="/pharma46-delivery-probe "+DAY), NOW) == "probe"


def test_probe_and_invalid_never_send(tmp_path):
    sender = MagicMock()
    outcome = delivery_request.execute(event(command="/pharma46-delivery-probe "+DAY), NOW,
                                       data_dir=tmp_path, sender=sender)
    assert outcome["status"] == "PROBE_NO_MAIL"
    assert outcome["rows"] == 46
    assert outcome["summary"]["unconfirmed"] == 46
    assert delivery_request.execute(event(issue=32), NOW, data_dir=tmp_path, sender=sender)["status"] == "REJECTED"
    sender.assert_not_called()


def test_fallback_sends_full_provisional_report_even_when_no_audit(tmp_path):
    sender = MagicMock(return_value={"status": "SMTP_ACCEPTED"})
    result = delivery_request.execute(event(), NOW, data_dir=tmp_path, clock=lambda: NOW, sender=sender)
    assert result["status"] == "SMTP_ACCEPTED"
    subject, body, day = sender.call_args.args
    assert day == DAY and sender.call_args.kwargs == {"fallback": True}
    assert "未確認46社" in subject
    assert "当日独立監査run ID: 未確認" in body
    assert [line.split("|")[1] for line in body.splitlines()
            if line.startswith("|") and line.split("|")[1] in ORDER] == ORDER
    sender.assert_called_once()


def test_expired_while_rendering(tmp_path):
    sender = MagicMock()
    result = delivery_request.execute(event(), NOW, data_dir=tmp_path,
                                       clock=lambda: NOW+timedelta(minutes=11), sender=sender)
    assert result["status"] == "WINDOW_EXPIRED"
    sender.assert_not_called()


def fake_transport(monkeypatch):
    for name in ("MAIL_USER", "MAIL_TO", "MAIL_APP_PASSWORD"):
        monkeypatch.setenv(name, "fixture@example.invalid")
    monkeypatch.setattr(delivery, "fallback_window", lambda *_: True)
    monkeypatch.setattr(delivery, "already_sent", MagicMock(return_value=False))
    monkeypatch.setattr(delivery, "ledger_exists", MagicMock(return_value=False))
    monkeypatch.setattr(delivery, "create_once", MagicMock(return_value=True))
    smtp = MagicMock()
    smtp.return_value.__enter__.return_value.send_message.return_value = {}
    monkeypatch.setattr(delivery.smtplib, "SMTP", smtp)
    return smtp.return_value.__enter__.return_value.send_message


def test_existing_reservation_or_acceptance_blocks_fallback(monkeypatch):
    send = fake_transport(monkeypatch)
    delivery.ledger_exists.side_effect = [False, True]
    assert delivery.send_report("fixture", "body", DAY, fallback=True)["status"] == "NOT_SENT_ALREADY_RESERVED"
    delivery.create_once.assert_not_called()
    send.assert_not_called()


def test_ambiguous_ledger_read_never_reserves(monkeypatch):
    send = fake_transport(monkeypatch)
    delivery.ledger_exists.side_effect = TimeoutError
    assert delivery.send_report("fixture", "body", DAY, fallback=True)["status"] == "NOT_SENT_LEDGER_CHECK_FAILED"
    delivery.create_once.assert_not_called()
    send.assert_not_called()


def test_second_imap_check_prevents_duplicate_after_reservation(monkeypatch):
    send = fake_transport(monkeypatch)
    delivery.already_sent.side_effect = [False, True]
    assert delivery.send_report("fixture", "body", DAY, fallback=True)["status"] == "RESERVED_ALREADY_SENT_IMAP"
    assert delivery.create_once.call_count == 1
    send.assert_not_called()


def test_second_imap_failure_never_sends(monkeypatch):
    send = fake_transport(monkeypatch)
    delivery.already_sent.side_effect = [False, TimeoutError]
    assert delivery.send_report("fixture", "body", DAY, fallback=True)["status"] == "RESERVED_IMAP_OUTCOME_UNKNOWN"
    assert delivery.create_once.call_count == 1
    send.assert_not_called()


def test_atomic_collision_and_success(monkeypatch):
    send = fake_transport(monkeypatch)
    delivery.create_once.side_effect = [False, True, True]
    assert delivery.send_report("fixture", "body", DAY, fallback=True)["status"] == "NOT_SENT_ALREADY_RESERVED"
    send.assert_not_called()
    result = delivery.send_report("fixture", "body", DAY, fallback=True)
    assert result["status"] == "SMTP_ACCEPTED"
    send.assert_called_once()
    assert delivery.create_once.call_args_list[1].args[0] == "delivery46/"+DAY+".json"
    assert delivery.create_once.call_args_list[2].args[0] == "delivery46/"+DAY+"-accepted.json"


def test_normal_window_unchanged():
    assert delivery.scheduled_window(DAY, NOW.replace(minute=12))
    assert not delivery.scheduled_window(DAY, NOW)
    assert delivery.fallback_window(DAY, NOW)
    assert not delivery.fallback_window(DAY, NOW.replace(minute=19))
    assert not delivery.fallback_window(DAY, NOW.replace(minute=45))
