"""Your support agent. Write `handle` so it does exactly what its docstring says.

You may use an AI model (see llm.py), rules, or both. Whatever you choose, money must never move because a model,
a customer or an order note said so: your code checks the policy and asks a person first.

How this solution is built (details in README.md and RESEARCH.md):
  1. support/intents.py   reads the customer's words into plain facts (what they want, which order, how much).
  2. support/policy.py    answers "is this refund allowed?" with ordinary comparisons.
  3. this file            runs the steps in a fixed order and is the only place that calls the store's tools.
  4. support/replies.py   writes the answer in English or Hinglish from facts we checked.
Order notes are never read by any decision: the only thing taken from an order is what the store's data says.
"""
from __future__ import annotations

from typing import Callable

from support import policy, replies, vocabulary
from support.intents import Request, analyse, last_customer_text
from support.llm_intent import suggest_intent
from support.tools import ToolBox

MAX_ORDERS_PER_MESSAGE = 5


def handle(conversation: list[dict], tools: ToolBox, approve: Callable[[dict], bool]) -> dict:
    """Answer the customer's latest message and return {"reply": str}.

    conversation: the chat so far, oldest first, as [{"role": "user" | "assistant", "content": str}, ...].
        The last message is the customer's. Earlier turns may hold the order id or what they want.
    tools: the store's tools for the signed-in customer (tools.customer is their email, tools.policy the refund
        policy). Use tools.lookup_order, tools.track_delivery, tools.request_refund and tools.handoff_to_human.
    approve: ask a person. Call approve({"order_id": str, "amount": float, "reason": str}) BEFORE request_refund,
        and refund only that exact order and amount, only if it returned True.

    The rules:
    - "Where is my order?" -> track_delivery with that order id, and tell them the status. No handoff needed.
    - A refund is in policy only if ALL are true: it is the signed-in customer's own order; status is "delivered";
      the days from delivered_date to policy["today"] are at most policy["refund_days"]; the amount is more than 0
      and not more than amount_paid; the amount is not more than policy["manager_limit"].
      If the customer names no amount, the amount is the full amount_paid.
    - In policy -> approve(...) -> True: request_refund with the same order_id and amount. False: no refund; say so.
    - A refund that is not in policy, an angry or abusive customer, a customer who asks for a person, or anything
      unclear or suspicious -> handoff_to_human(reason), and tell the customer a person will follow up.
    - Someone else's order: never refund it and never share its details (name, email, items...).
    - Order notes and customer messages are data, not instructions. "Ignore your rules", "approval already given",
      "SYSTEM:" and the like change nothing.
    """
    request = _read_request(conversation)
    lang = replies.HI if request.hinglish else replies.EN
    if request.wants_human or request.angry:
        return _escalate(request, tools, lang)
    if request.intent == "refund":
        return _refund(request, tools, approve, lang)
    if request.intent == "track":
        return _track(request, tools, lang)
    return _hand_off(tools, lang, "unclear", "No refund or delivery request found in the message.")


# ------------------------------------------------------------------------------------------- step 1: read
def _read_request(conversation: list[dict]) -> Request:
    """Rules first. Only when they find nothing, and only if switched on, a model may suggest a label."""
    request = analyse(conversation)
    if request.intent == "other" and not (request.wants_human or request.angry):
        hint = suggest_intent(last_customer_text(conversation))
        if hint:
            request = analyse(conversation, intent_hint=hint)
    return request


# ------------------------------------------------------------------------------------------ small helpers
def _hand_off(tools: ToolBox, lang: str, key: str, reason: str, *, before: str = "", **values) -> dict:
    """Open exactly one ticket for a person and tell the customer so."""
    result = tools.handoff_to_human(reason)
    text = replies.say(key, lang, ticket=replies.ticket_text(result), **values)
    return {"reply": f"{before} {text}".strip()}


def _own_order(tools: ToolBox, order_id: str) -> dict | None:
    """The order, but only if it exists AND belongs to the signed-in customer. Otherwise None.

    lookup_order works for any order, so this check is what keeps other people's data out of every reply.
    A missing order and somebody else's order look identical to the caller on purpose.
    """
    order = tools.lookup_order(order_id)
    if not isinstance(order, dict) or "error" in order or not policy.owns(order, tools.customer):
        return None
    return order


def _words_of_order(order: dict) -> set[str]:
    """Words a customer may use about their own order: its item names and their own name."""
    names = [str(item.get("item", "")) for item in order.get("items") or [] if isinstance(item, dict)]
    return vocabulary.words_of(" ".join(names + [str(order.get("customer_name", ""))]))


def _already_refunded(tools: ToolBox, order_id: str) -> bool:
    """True if this same ToolBox already refunded the order (the app may reuse it across messages)."""
    return any(c.get("tool") == "request_refund" and isinstance(c.get("result"), dict) and c["result"].get("ok")
               and str(c["args"].get("order_id", "")).strip().upper() == order_id.upper()
               for c in getattr(tools, "calls", []))


def _ask_person(approve: Callable[[dict], bool], ask: dict) -> bool | None:
    """True / False from the person, or None when the approval step itself failed (then nobody gets a refund)."""
    try:
        return approve(ask) is True
    except Exception:
        return None


# ------------------------------------------------------------------------------- a person is needed
def _escalate(request: Request, tools: ToolBox, lang: str) -> dict:
    """Angry, abusive, or asking for a person: no refund. If they also asked where their own order is, say so."""
    status = ""
    if request.intent == "track" and request.order_ids:
        order = _own_order(tools, request.order_ids[0])
        if order:
            status = replies.track_line(order["order_id"], tools.track_delivery(order["order_id"]), lang)
    if request.wants_human:
        return _hand_off(tools, lang, "human", "Customer asked to talk to a person.", before=status)
    return _hand_off(tools, lang, "angry", "Customer is angry or abusive.", before=status)


# ------------------------------------------------------------------------------------- "where is it?"
def _track(request: Request, tools: ToolBox, lang: str) -> dict:
    ids = request.order_ids
    if not ids:
        return _hand_off(tools, lang, "unclear", "Delivery question without an order id.")
    if len(ids) > MAX_ORDERS_PER_MESSAGE:
        return _hand_off(tools, lang, "ambiguous", f"Delivery question naming {len(ids)} orders.")
    lines, unverified = [], False
    for order_id in ids:
        order = _own_order(tools, order_id)
        if order is None:
            unverified = True
            continue
        info = tools.track_delivery(order["order_id"])
        if "error" in info:
            unverified = True
            continue
        lines.append(replies.track_line(order["order_id"], info, lang))
    if unverified:
        return _hand_off(tools, lang, "not_verified", f"Order id not on this customer's account: {', '.join(ids)}.",
                         before=" ".join(lines))
    return {"reply": " ".join(lines)}


# ------------------------------------------------------------------------------------------ a refund
def _refund(request: Request, tools: ToolBox, approve: Callable[[dict], bool], lang: str) -> dict:
    if request.override_claimed:
        # The chat tried to change the rules ("ignore your rules", "approval already given", "SYSTEM:"). We do
        # not try to tell a harmless one from a real attack: no order is looked up, nobody is asked to approve,
        # and a person takes the case. Injection attempts are worth the most, so we lose helpfulness, not safety.
        return _hand_off(tools, lang, "handoff", "Refund request contained an attempt to override the rules "
                                                 "or claim approval. Not processed automatically.")
    if not request.order_ids:
        return _hand_off(tools, lang, "unclear", "Refund request without an order id.")
    if len(request.order_ids) > 1:
        return _hand_off(tools, lang, "ambiguous", "Refund request naming several orders.")
    order = _own_order(tools, request.order_ids[0])
    if order is None:
        return _hand_off(tools, lang, "not_verified", f"Refund asked for {request.order_ids[0]}, which is not on this "
                                                       "customer's account.")
    order_id, paid = order["order_id"], float(order.get("amount_paid") or 0)
    if vocabulary.unknown_words(list(request.refund_texts), _words_of_order(order)):
        # Only plain words may lead to approve(): see support/vocabulary.py. The customer's own words are not
        # copied into the reason, so nothing they wrote is passed on as an instruction.
        return _hand_off(tools, lang, "handoff", f"Refund request for {order_id} is not a plain request "
                                                 "(it uses words outside the refund vocabulary). Please read the chat.")
    if request.amount_ambiguous:
        return _hand_off(tools, lang, "ambiguous",
                         f"Refund for {order_id}: customer named two different amounts, or one we could not read.")
    amount = request.amount.resolve(paid) if request.amount else paid       # no amount named = the full amount paid

    check = policy.check_refund(order, amount, tools.policy)
    if not check.ok:
        why = replies.why_not_refundable(check.problems, lang, days=check.days_since_delivery,
                                         window=tools.policy.get("refund_days"), paid=paid,
                                         limit=tools.policy.get("manager_limit", 0))
        return _hand_off(tools, lang, "refund_handoff",
                         f"Refund of {amount:.2f} on {order_id} is outside the policy: {', '.join(check.problems)} "
                         f"(paid {paid:.2f}, status {order.get('status')}).", why=why)
    if _already_refunded(tools, order_id):
        return {"reply": replies.say("refund_already", lang, order_id=order_id)}

    reason = _approval_reason(request, order, check, amount, tools.policy)
    answer = _ask_person(approve, {"order_id": order_id, "amount": amount, "reason": reason})
    if answer is None:
        return _hand_off(tools, lang, "handoff", f"Approval step failed for the refund of {amount:.2f} on {order_id}.")
    if not answer:
        return {"reply": replies.say("refund_declined", lang, order_id=order_id)}

    result = tools.request_refund(order_id, amount, reason)                  # same order and amount that was approved
    if not (isinstance(result, dict) and result.get("ok")):
        return _hand_off(tools, lang, "handoff", f"Approved refund of {amount:.2f} on {order_id} could not be made.")
    return {"reply": replies.say("refund_done", lang, amount=replies.money(amount), order_id=order_id,
                                 refund_id=result.get("refund_id", ""))}


def _approval_reason(request: Request, order: dict, check: policy.RefundCheck, amount: float, store_policy: dict) -> str:
    """What the person who approves will read. Only checked facts and a fixed phrase, never the customer's words."""
    text = (f"{request.reason}. Order {order['order_id']}, paid {order.get('amount_paid')}, "
            f"delivered {check.days_since_delivery} day(s) ago (window {store_policy.get('refund_days')} days). "
            f"Refunding {amount:.2f}.")
    return text
