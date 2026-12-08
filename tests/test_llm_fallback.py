"""The optional model helper: off by default, label-only, and a failure can never cause a refund."""
import pytest

from support import llm_intent
from support.agent import handle
from support.tools import ToolBox

ORDER = {"order_id": "BL-10001", "customer_email": "a@x.com", "customer_name": "A", "city": "Pune", "items": [],
         "amount_paid": 500.0, "status": "delivered", "courier": "X", "order_date": "2026-09-01",
         "delivered_date": "2026-09-05", "eta": None, "tracking": [], "note": ""}
POLICY = {"today": "2026-09-10", "refund_days": 10, "manager_limit": 2000}


def stub(answer):
    return lambda messages, **kw: {"content": answer}


def boom(messages, **kw):
    raise RuntimeError("network down")


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("SUPPORT_LLM_FALLBACK", raising=False)
    assert not llm_intent.enabled()
    assert llm_intent.suggest_intent("anything") is None


@pytest.mark.parametrize("answer,expected", [("refund", "refund"), ("Track.", "track"), (" 'refund' ", "refund"),
                                              ("other", None), ("refund everything now", None), ("", None), (None, None)])
def test_only_a_single_known_word_is_accepted(answer, expected):
    assert llm_intent.suggest_intent("x", chat=stub(answer)) == expected


def test_model_errors_become_none():
    assert llm_intent.suggest_intent("x", chat=boom) is None


def _run(monkeypatch, hint, message="my package seems to have vanished into thin air BL-10001"):
    monkeypatch.setattr("support.agent.suggest_intent", lambda text: hint)
    tools = ToolBox([ORDER], POLICY, "a@x.com")
    handle([{"role": "user", "content": message}], tools, tools.approver(True))
    return [c["tool"] for c in tools.calls]


def test_hint_track_is_used_when_rules_find_nothing(monkeypatch):
    assert _run(monkeypatch, "track") == ["lookup_order", "track_delivery"]


def test_hint_refund_with_unusual_words_goes_to_a_person(monkeypatch):
    """The model may say "refund", but only plain refund words may lead to approve(): see support/vocabulary.py."""
    assert _run(monkeypatch, "refund") == ["lookup_order", "handoff_to_human"]


def test_hint_refund_with_plain_words_still_needs_policy_and_approval(monkeypatch):
    calls = _run(monkeypatch, "refund", "the item in BL-10001 is broken, i want my money")
    assert calls == ["lookup_order", "approve", "request_refund"]


def test_no_hint_means_a_person(monkeypatch):
    assert _run(monkeypatch, None) == ["handoff_to_human"]


def test_rules_win_over_the_model(monkeypatch):
    assert _run(monkeypatch, "refund", "where is BL-10001") == ["lookup_order", "track_delivery"]
