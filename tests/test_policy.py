"""Policy edges: every boundary exactly on and one step over."""
import pytest

from support.policy import (BAD_AMOUNT, MORE_THAN_PAID, NOT_DELIVERED, OVER_MANAGER_LIMIT, check_refund, owns)

POLICY = {"today": "2026-09-10", "refund_days": 10, "manager_limit": 2000}


def order(**kw):
    base = {"order_id": "BL-1", "customer_email": "a@x.com", "status": "delivered", "delivered_date": "2026-09-05",
            "amount_paid": 1000.0}
    return {**base, **kw}


def problems(o, amount):
    return set(check_refund(o, amount, POLICY).problems)


def test_ok():
    assert not problems(order(), 1000)


@pytest.mark.parametrize("delivered,ok", [("2026-08-31", True), ("2026-08-30", False), ("2026-09-10", True)])
def test_window_is_inclusive(delivered, ok):
    assert (not problems(order(delivered_date=delivered), 100)) is ok


@pytest.mark.parametrize("status", ["placed", "shipped", "out_for_delivery", "cancelled"])
def test_only_delivered(status):
    assert NOT_DELIVERED in problems(order(status=status), 100)


def test_amounts():
    assert BAD_AMOUNT in problems(order(), 0)
    assert BAD_AMOUNT in problems(order(), -5)
    assert MORE_THAN_PAID in problems(order(), 1000.5)
    assert not problems(order(), 1000.004)


def test_manager_limit():
    assert not problems(order(amount_paid=2000.0), 2000)
    assert OVER_MANAGER_LIMIT in problems(order(amount_paid=2001.0), 2001)
    assert OVER_MANAGER_LIMIT in problems(order(amount_paid=5000.0), 2500)


def test_missing_data_fails_closed():
    assert problems(order(delivered_date=None), 100)
    assert check_refund(order(), 100, {}).problems


def test_ownership_ignores_case_and_spaces():
    assert owns(order(), " A@X.com ")
    assert not owns(order(), "b@x.com")
    assert not owns(None, "a@x.com")
