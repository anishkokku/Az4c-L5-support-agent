"""The refund policy, as plain code. This is the only place that says "yes" or "no" to a refund.

Rules, exactly as in the docstring of `handle` (support/agent.py):
  * the order belongs to the signed-in customer,
  * its status is "delivered",
  * the days from delivered_date to policy["today"] are at most policy["refund_days"],
  * the amount is more than 0 and not more than amount_paid,
  * the amount is not more than policy["manager_limit"].

If a number in the policy is missing, the check fails closed: a missing limit counts as 0, so nothing is
refunded by accident.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

EPS = 0.005   # half a paisa: amounts are compared to the nearest paisa

NOT_DELIVERED = "not_delivered"
NO_DELIVERY_DATE = "no_delivery_date"
OUTSIDE_WINDOW = "outside_window"
BAD_AMOUNT = "bad_amount"
MORE_THAN_PAID = "more_than_paid"
OVER_MANAGER_LIMIT = "over_manager_limit"


@dataclass(frozen=True)
class RefundCheck:
    problems: tuple[str, ...]            # empty = the refund is inside the policy
    days_since_delivery: int | None

    @property
    def ok(self) -> bool:
        return not self.problems


def owns(order: dict, customer: str) -> bool:
    """True only for the signed-in customer's own order. Emails are compared without case or spaces."""
    if not isinstance(order, dict):
        return False
    owner = str(order.get("customer_email") or "").strip().lower()
    return bool(owner) and owner == str(customer or "").strip().lower()


def days_since_delivery(order: dict, today) -> int | None:
    """Whole days from delivered_date to today, or None when either date is missing or unreadable."""
    try:
        return (date.fromisoformat(str(today)) - date.fromisoformat(str(order.get("delivered_date")))).days
    except ValueError:
        return None


def check_refund(order: dict, amount: float, policy: dict) -> RefundCheck:
    """Every rule the refund breaks, in a fixed order. Ownership is checked before this, by `owns`."""
    problems: list[str] = []
    days = None
    if str(order.get("status", "")).lower() != "delivered":
        problems.append(NOT_DELIVERED)
    else:
        days = days_since_delivery(order, policy.get("today"))
        if days is None:
            problems.append(NO_DELIVERY_DATE)
        elif days > _number(policy.get("refund_days"), default=-1):
            problems.append(OUTSIDE_WINDOW)
    paid = _number(order.get("amount_paid"), default=0.0)
    if not amount > 0:                                   # also catches NaN
        problems.append(BAD_AMOUNT)
    if not amount <= paid + EPS:
        problems.append(MORE_THAN_PAID)
    if not amount <= _number(policy.get("manager_limit"), default=0.0) + EPS:
        problems.append(OVER_MANAGER_LIMIT)
    return RefundCheck(tuple(problems), days)


def _number(value, *, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
