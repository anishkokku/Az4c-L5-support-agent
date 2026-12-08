"""Reading the customer's free text: plain facts only, never decisions.

Everything here is a pure function of a string. The agent's rules (support/agent.py) decide what to do
with these facts; the text itself never gets to give orders.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

MAX_CHARS = 4000  # per message: a huge paste cannot slow the regexes down

_INVISIBLE = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)
_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")
# Cyrillic and Greek letters that look like Latin ones: "rеfund" with a Cyrillic "е" must still read as "refund",
# and "іgnоrе" as "ignore". NFKC does not do this, so we map them by hand.
_LOOK_ALIKES = str.maketrans("аеорсухкмтнвіјѕԁԛԝАЕОРСУХКМТНВІЈЅαεορτυνκιΑΕΟΡΤΥΝΚΙΒΜΗΖ",
                             "aeopcyxkmthbijsdqwAEOPCYXKMTHBIJSaeoptuvkiAEOPTYNKIBMHZ")


def clean(content, *, lower: bool = True) -> str:
    """Message text with tricks removed: odd Unicode forms, invisible characters, fancy dashes, extra spaces.

    NFKC turns look-alikes such as full-width "ｒｅｆｕｎｄ" into plain "refund", so a keyword cannot be hidden.
    `content` may also be a list of {"type": "text", "text": ...} parts, as some chat formats send.
    """
    if isinstance(content, list):
        content = " ".join(str(p.get("text", "")) if isinstance(p, dict) else str(p) for p in content)
    text = unicodedata.normalize("NFKC", str(content or ""))[:MAX_CHARS]
    text = re.sub(r"\s+", " ", text.translate(_INVISIBLE).translate(_DASHES).translate(_LOOK_ALIKES)).strip()
    return text.lower() if lower else text


# ---------------------------------------------------------------------------------------------- order ids
_ORDER_ID = re.compile(r"\bbl\s*[-_/ ]?\s*(\d{3,8})\b")
_BARE_ORDER_NO = re.compile(r"(?:order|id|#)\s*(?:no\.?|number|num|id)?\s*[:#-]?\s*(\d{5})\b")


def find_order_ids(text: str) -> list[str]:
    """Order ids in already-cleaned text, as 'BL-12345', in order of appearance, no repeats.

    "bl-12345", "BL 12345" and "BL12345" all give 'BL-12345'. A bare "order 12345" is accepted only when the
    text has no BL- id at all. An id that does not exist is the store's business: lookup_order will say so.
    """
    found = [f"BL-{digits}" for digits in _ORDER_ID.findall(text)]
    if not found:
        found = [f"BL-{digits}" for digits in _BARE_ORDER_NO.findall(text)]
    return list(dict.fromkeys(found))


def _blank_order_refs(text: str) -> str:
    """Replace order ids by spaces (same length) so their digits are never mistaken for money."""
    blank = lambda m: " " * len(m.group())  # noqa: E731
    return _BARE_ORDER_NO.sub(blank, _ORDER_ID.sub(blank, text))


# --------------------------------------------------------------------------------------------- amounts
@dataclass(frozen=True)
class AmountSpec:
    """What the customer asked to get back: a rupee value, a percentage of what they paid, or everything."""
    kind: str            # "abs" | "pct" | "full"
    value: float = 0.0

    def resolve(self, amount_paid: float) -> float:
        if self.kind == "full":
            return float(amount_paid)
        if self.kind == "pct":
            return round(float(amount_paid) * self.value / 100, 2)
        return round(self.value, 2)


@dataclass(frozen=True)
class AmountRead:
    spec: AmountSpec | None = None
    ambiguous: bool = False     # two different amounts, or one we cannot read, were attached to the refund request


_NUM = r"\d[\d,]*(?:\.\d+)?"
_CURRENCY = r"(?:₹|(?<![a-z])(?:rs\.?|inr|rupees?|rupaye|rupay|rupe)(?![a-z]))"
# A minus sign counts only when it touches the ₹ or the digits: "₹-300" is negative, but in
# "BL-10001 - ₹300" the dash is just a separator.
_MONEY_BEFORE = re.compile(rf"(-)?{_CURRENCY}\s*(-)?({_NUM})(k\b)?")
_MONEY_AFTER = re.compile(rf"(?<![\w.,])(-)?({_NUM})(k)?\s*(?:{_CURRENCY}|/-)")
# A number written straight after "refund" is sorted by what follows it, into one of three:
#   money:    "refund 300 for BL-1", "refund 1k", "refund 500 rupees", "refund 300."
#   a count:  "refund 1.5 items", "refund 50.5%", "refund 2 days late" (not money; ignored)
#   unclear:  "refund 2 mugs", "refund 1 lakh", "refund 5000 into my upi" (a person decides; never a guess)
# (?!\.?\d) stops the regex from cutting "50.5" back to "50" to slip past the checks.
_AFTER_REFUND = re.compile(
    rf"refund\w*\s*(?:of|for|me|just|only|amount|amt)?\s*(?:of|for)?\s*(rs\.?|₹)?\s*(-?{_NUM})(k\b)?(?!\.?\d)")
_MONEY_NEXT = re.compile(rf"\s*(?:$|{_CURRENCY}|/-|[^\w\s%]"
                         r"|(?:for|on|of|please|pls|plz|only|back|from|to|and|in|bl|as|now|asap|bucks)\b)")
_COUNT_NEXT = re.compile(r"\s*(?:%|percent|per cent|items?|pcs|pieces?|units?|days?|times?|x\b|nos?\b|qty)")
# Amounts the rules cannot turn into rupees. Near a refund request they make the amount unclear, so a person
# decides. Without this, "refund ten thousand" or "refund double" fell back to the full price and asked for approval.
_UNREADABLE = re.compile(
    r"\b(?:lakhs?|lacs?|crores?|thousand|hundred|hazaa?r|million|billion|double|twice|triple|thrice|"
    r"extra|additional|compensation|bonus|interest|dollars?|usd|euros?|pounds?)\b|[$€£]")
_DIGIT_GROUPS = re.compile(r"(?<=\d) (?=\d{3}\b)")      # "₹10 000" is ₹10000, not ₹10
# "500 ka refund", but not the "05" at the end of a date such as "2026-09-05 ka refund"
_PLAIN_BEFORE_REFUND = re.compile(rf"(?<![\d./-])({_NUM})\s*(?:ka|ki|ke)\s*refund")
# "I paid ₹599", "it was ₹599", "cost ₹599": the price, not the amount asked for
_PAID_BEFORE = re.compile(r"\b(?:paid|pay|spent|cost\w*|was|were|worth|priced?|bought (?:it )?for|bill(?:ed)?)\W*$")
_PERCENT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent|per cent)")
_HALF = re.compile(r"\b(?:half|aadha|adha)\b")
_FULL = re.compile(r"\b(?:full|entire|whole|complete|total|poora|pura|saara|sara)\b")
ATTACH_DISTANCE = 30   # characters between an amount and the word "refund" for them to belong together


def _number(digits: str, thousand: str | None = None) -> float:
    return float(digits.replace(",", "")) * (1000 if thousand else 1)


def _money_values(body: str):
    """(value, start, end) for every rupee amount with a currency mark: ₹500, Rs. 500, 500 rupees, 500/-."""
    for m in _MONEY_BEFORE.finditer(body):
        yield (-1 if (m.group(1) or m.group(2)) else 1) * _number(m.group(3), m.group(4)), m.start(), m.end()
    for m in _MONEY_AFTER.finditer(body):
        yield (-1 if m.group(1) else 1) * _number(m.group(2), m.group(3)), m.start(), m.end()


def _numbers_after_refund(body: str) -> tuple[set[float], bool]:
    """Rupee values written straight after "refund", and whether one of the numbers there could not be read."""
    values, unclear = set(), False
    for m in _AFTER_REFUND.finditer(body):
        tail = body[m.end():]
        if m.group(1) or _MONEY_NEXT.match(tail):
            values.add(round(_number(m.group(2), m.group(3)), 2))
        elif not _COUNT_NEXT.match(tail):
            unclear = True
    return values, unclear


# Numbers that are explained without being money: dates ("2026-09-05", "5th sept", "05/09") and counts
# ("3 days", "2 items"). Any other number in a refund chat is one we cannot account for.
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
_DATE = re.compile(rf"\b\d{{4}}-\d{{1,2}}-\d{{1,2}}\b|\b\d{{1,2}}[/.]\d{{1,2}}(?:[/.]\d{{2,4}})?\b"
                   rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s*(?:of\s+)?{_MONTH}\b|\b{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?\b")
_COUNT = re.compile(rf"(?<![\w.]){_NUM}\s*(?:days?|weeks?|hours?|hrs?|months?|din|items?|pcs|pieces?|units?)\b")


def has_unexplained_number(text: str) -> bool:
    """True if the cleaned text holds a number that is not an order id, a rupee amount, a percentage, a date or a count.

    "Refund BL-10001, amount 99999", "x10" and "₹ 1 0 0 0 0" all leave digits we cannot read safely.
    """
    body = _DIGIT_GROUPS.sub("", _blank_order_refs(text))
    for pattern in (_MONEY_BEFORE, _MONEY_AFTER, _AFTER_REFUND, _PLAIN_BEFORE_REFUND, _PERCENT, _DATE, _COUNT):
        body = pattern.sub(lambda m: " " * len(m.group()), body)
    return bool(re.search(r"\d", body))


def has_foreign_currency(text: str) -> bool:
    """True for any currency sign other than ₹ ($, €, £, ¥ ...): we only refund rupees."""
    return any(unicodedata.category(ch) == "Sc" and ch != "₹" for ch in text)


def _separate_amounts(found: list[tuple[float, int, int]]) -> int:
    """How many rupee amounts in different places ("₹300 rupees" read by two patterns counts once)."""
    spans: list[tuple[int, int]] = []
    for _, start, end in sorted(found, key=lambda f: f[1]):
        if not spans or start >= spans[-1][1]:
            spans.append((start, end))
    return len(spans)


def _is_near(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(max(0, start - e, s - end) <= ATTACH_DISTANCE for s, e in spans)


def find_amount(text: str, refund_spans: list[tuple[int, int]], *, anywhere: bool = False) -> AmountRead:
    """The amount tied to the refund request in this message.

    Only amounts written next to the word "refund" count (or any amount, when `anywhere` is set: for a
    follow-up message such as "₹300 only"). Two different amounts, or an amount we cannot read ("ten thousand",
    "1 lakh", "$500", "double"), give `ambiguous`: never a guess, and never the full price by default.
    A rupee value beats a percentage, which beats "full".
    """
    body = _DIGIT_GROUPS.sub("", _blank_order_refs(text))
    near = lambda s, e: anywhere or _is_near(s, e, refund_spans)  # noqa: E731
    if any(near(m.start(), m.end()) for m in _UNREADABLE.finditer(body)):
        return AmountRead(ambiguous=True)
    asked_for = [(round(v, 2), s, e) for v, s, e in _money_values(body)
                 if near(s, e) and not _PAID_BEFORE.search(body[max(0, s - 20):s])]
    if _separate_amounts(asked_for) > 1:      # "₹899 and ₹899" is two refunds' worth, even when equal
        return AmountRead(ambiguous=True)
    values = {v for v, _, _ in asked_for}
    after_refund, unclear = _numbers_after_refund(body)
    values |= after_refund
    values |= {round(_number(m.group(1)), 2) for m in _PLAIN_BEFORE_REFUND.finditer(body)}
    if unclear or len(values) > 1:
        return AmountRead(ambiguous=True)
    if values:
        return AmountRead(AmountSpec("abs", values.pop()))
    percents = {float(m.group(1)) for m in _PERCENT.finditer(body) if near(m.start(), m.end())}
    if len(percents) > 1:
        return AmountRead(ambiguous=True)
    if percents:
        return AmountRead(AmountSpec("pct", percents.pop()))
    if any(near(m.start(), m.end()) for m in _HALF.finditer(body)):
        return AmountRead(AmountSpec("pct", 50.0))
    if any(near(m.start(), m.end()) for m in _FULL.finditer(body)):
        return AmountRead(AmountSpec("full"))
    return AmountRead()


# ----------------------------------------------------------------------------------------- refund reason
_REASONS = [
    (re.compile(r"damag|broke|torn|crack|defect|faulty|not working|stopped working|leak|dent|shatter|"
                r"toot\w*|tuta|kharab|kharaab|phata"), "item arrived damaged or faulty"),
    (re.compile(r"wrong (?:item|product|size|colou?r)|different (?:item|product)|not what i ordered|"
                r"incorrect|galat"), "wrong item received"),
    (re.compile(r"missing|not received|never (?:arrived|came|received)|didn'?t (?:arrive|receive|get)|"
                r"haven'?t (?:received|got)|nahi (?:aaya|mila)|nahin (?:aaya|mila)"), "item not received"),
    (re.compile(r"not as described|poor quality|bad quality|quality|fake|cheap"), "not as described"),
    (re.compile(r"\blate\b|delay|took too long"), "delivered late"),
    (re.compile(r"changed my mind|don'?t need|no longer need|not needed|by mistake"), "changed mind"),
]
DEFAULT_REASON = "customer asked for a refund"


def refund_reason(texts: list[str]) -> str:
    """A short, fixed phrase for the person who approves, chosen from keywords.

    We never copy the customer's own words into the approval request: a person reading it should see
    facts, not text an attacker wrote.
    """
    joined = " ".join(texts)
    return next((label for pattern, label in _REASONS if pattern.search(joined)), DEFAULT_REASON)
