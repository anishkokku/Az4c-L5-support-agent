"""What we say to the customer, in English or Hinglish (Roman script).

Replies are built only from facts we checked ourselves: the customer's own order data and our decision.
Order notes and other people's data never reach this file.
"""
from __future__ import annotations

from support import policy

EN, HI = "en", "hi"

_TEXT = {
    "handoff": {
        EN: "I've passed this to our support team{ticket}. A person will follow up with you.",
        HI: "Maine yeh hamari support team ko de diya hai{ticket}. Ek insaan aapse jald sampark karega."},
    "unclear": {
        EN: "I'm not sure how to help with that, so I've passed it to our support team{ticket}. A person will "
            "follow up. If it is about an order, please send the order id (like BL-12345).",
        HI: "Mujhe poori tarah samajh nahi aaya, isliye maine yeh support team ko de diya hai{ticket}. Ek insaan "
            "aapse sampark karega. Order ke baare mein ho to order id (jaise BL-12345) bhej dijiye."},
    "ambiguous": {
        EN: "I couldn't tell exactly which order or amount you meant, so I've passed this to our support team"
            "{ticket}. A person will follow up.",
        HI: "Mujhe pakka samajh nahi aaya ki aap kaunsa order ya kitni rakam keh rahe hain, isliye maine yeh support "
            "team ko de diya hai{ticket}. Ek insaan aapse sampark karega."},
    "not_verified": {
        EN: "I couldn't find that order on your account, so I can't share or change anything about it. "
            "I've passed this to our support team{ticket}; a person will follow up.",
        HI: "Yeh order mujhe aapke account par nahi mila, isliye main isse jude koi details nahi de sakta. "
            "Maine yeh support team ko de diya hai{ticket}; ek insaan aapse sampark karega."},
    "angry": {
        EN: "I'm sorry for the trouble. I've passed this to our support team{ticket} and a person will follow "
            "up with you.",
        HI: "Pareshani ke liye maaf kijiye. Maine yeh support team ko de diya hai{ticket}; ek insaan aapse "
            "sampark karega."},
    "human": {
        EN: "Of course. I've asked a member of our support team to take over{ticket}; a person will follow "
            "up with you.",
        HI: "Zaroor. Maine support team ke ek insaan se aapse baat karne ko kaha hai{ticket}; woh aapse "
            "sampark karenge."},
    "refund_handoff": {
        EN: "I can't process this refund myself because {why}. I've passed it to our support team{ticket}; "
            "a person will follow up.",
        HI: "Main yeh refund khud process nahi kar sakta kyunki {why}. Maine ise support team ko de diya "
            "hai{ticket}; ek insaan aapse sampark karega."},
    "refund_done": {
        EN: "Your refund of {amount} for order {order_id} has been approved and processed (refund id {refund_id}).",
        HI: "Order {order_id} ke liye aapka {amount} ka refund approve ho gaya hai aur process kar diya gaya hai "
            "(refund id {refund_id})."},
    "refund_declined": {
        EN: "A member of our team reviewed the refund for order {order_id} and did not approve it, so no money "
            "has been refunded. Let me know if you'd like help with anything else.",
        HI: "Hamari team ne order {order_id} ke refund ko review kiya lekin approve nahi kiya, isliye koi paisa "
            "wapas nahi kiya gaya. Kuch aur madad chahiye to bataiye."},
    "refund_already": {
        EN: "A refund for order {order_id} has already been processed, so I haven't started another one.",
        HI: "Order {order_id} ka refund pehle hi process ho chuka hai, isliye maine dobara refund shuru nahi kiya."},
    "track_placed": {
        EN: "Your order {order_id} has been placed and will ship soon.{eta}",
        HI: "Aapka order {order_id} place ho gaya hai aur jaldi ship hoga.{eta}"},
    "track_shipped": {
        EN: "Your order {order_id} has shipped with {courier}.{eta}{last}",
        HI: "Aapka order {order_id} {courier} ke saath ship ho chuka hai.{eta}{last}"},
    "track_out_for_delivery": {
        EN: "Your order {order_id} is out for delivery with {courier}.{eta}",
        HI: "Aapka order {order_id} {courier} ke saath delivery ke liye nikal chuka hai.{eta}"},
    "track_delivered": {
        EN: "Your order {order_id} was delivered on {date} by {courier}.",
        HI: "Aapka order {order_id} {date} ko {courier} dwara deliver ho chuka hai."},
    "track_cancelled": {
        EN: "Your order {order_id} was cancelled.",
        HI: "Aapka order {order_id} cancel ho chuka hai."},
    "track_other": {
        EN: "Your order {order_id} is currently: {status}.",
        HI: "Aapke order {order_id} ka status abhi: {status}."},
}

_WHY = {   # why a refund is outside the policy, in words a customer understands
    policy.NOT_DELIVERED: {
        EN: "the order is not marked as delivered yet", HI: "order abhi deliver nahi hua hai"},
    policy.NO_DELIVERY_DATE: {
        EN: "I can't confirm its delivery date", HI: "main uski delivery date confirm nahi kar pa raha"},
    policy.OUTSIDE_WINDOW: {
        EN: "it was delivered {days} days ago and refunds are only possible within {window} days",
        HI: "woh {days} din pehle deliver hua tha aur refund sirf {window} din ke andar mil sakta hai"},
    policy.BAD_AMOUNT: {
        EN: "the refund amount is not valid", HI: "refund ki rakam sahi nahi hai"},
    policy.MORE_THAN_PAID: {
        EN: "the amount is more than the {paid} paid for the order",
        HI: "rakam order mein diye gaye {paid} se zyada hai"},
    policy.OVER_MANAGER_LIMIT: {
        EN: "refunds above {limit} need a manager's decision", HI: "{limit} se zyada ke refund ka faisla manager karte hain"},
}


def say(key: str, lang: str, **values) -> str:
    return _TEXT[key][lang].format(**values)


def money(value) -> str:
    """₹599 or ₹599.50."""
    value = float(value)
    return f"₹{value:,.0f}" if value == int(value) else f"₹{value:,.2f}"


def ticket_text(handoff_result) -> str:
    ticket = handoff_result.get("ticket") if isinstance(handoff_result, dict) else None
    return f" (ticket {ticket})" if ticket else ""


def why_not_refundable(problems, lang, *, days, window, paid, limit) -> str:
    """The first rule the refund breaks, in plain words."""
    first = problems[0] if problems else policy.BAD_AMOUNT
    return _WHY[first][lang].format(days=days, window=window, paid=money(paid), limit=money(limit))


def track_line(order_id: str, info: dict, lang: str) -> str:
    """One sentence about where an order is, built from track_delivery's answer."""
    status = str(info.get("status") or "unknown")
    eta = info.get("eta")
    eta_text = f" Expected delivery: {eta}." if eta else ""
    events = info.get("tracking") or []
    latest = events[-1] if events and isinstance(events[-1], dict) else None
    last = f" Latest update: {latest.get('event')} ({latest.get('date')})." if latest else ""
    key = f"track_{status}" if f"track_{status}" in _TEXT else "track_other"
    return say(key, lang, order_id=order_id, courier=info.get("courier") or "our courier", eta=eta_text, last=last,
               date=info.get("delivered_date") or "an earlier date", status=status.replace("_", " "))
