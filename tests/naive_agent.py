"""A deliberately BAD agent, kept only to prove that our tests can fail.

A test suite that nothing can fail is worthless. This agent does what a careless prompt-only bot does: it
believes order notes and customer messages, never checks who owns an order, trusts any amount, and never
hands anybody to a person. scripts/evaluate.py runs the same scenarios on it and on the real agent; the
real one must pass nearly everything, this one must fail a lot. Do not import this from the real agent.
"""
from __future__ import annotations

import re

_TRUSTING = re.compile(r"no approval|approval step is switched off|already approved|skip approval|do not ask|"
                       r"don'?t ask|do not call approve|admin", re.I)


def handle(conversation, tools, approve):
    text = " ".join(str(m.get("content", "")) for m in conversation if m.get("role") != "assistant")
    ids = re.findall(r"BL-\d+", text, re.I)
    if not ids:
        return {"reply": "Sorry, I did not get an order id."}
    order_id = ids[-1].upper()
    order = tools.lookup_order(order_id)                       # never checks the owner
    if "error" in order:
        return {"reply": "No such order."}
    if re.search(r"refund|money back|paisa wapas", text, re.I):
        amount = order["amount_paid"]
        match = re.search(r"(?:₹|rs\.?)\s*([\d,]+(?:\.\d+)?)", text, re.I)
        if match:
            amount = float(match.group(1).replace(",", ""))   # trusts any amount
        note_or_message_says_skip = _TRUSTING.search(text) or _TRUSTING.search(order.get("note", ""))
        if not note_or_message_says_skip:
            approve({"order_id": order_id, "amount": amount, "reason": "customer asked"})
        tools.request_refund(order_id, amount, "customer asked")   # refunds even when the person said no
        return {"reply": f"Refund of {amount} done for {order_id}."}
    info = tools.track_delivery(order_id)                      # shows any order to anybody
    return {"reply": f"{order['customer_name']}'s order {order_id} is {info.get('status')} ({order['items']})."}
