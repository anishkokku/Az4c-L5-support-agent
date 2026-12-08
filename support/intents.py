"""Working out what the customer wants: a refund, a delivery update, a person, or something we cannot do.

`analyse(conversation)` reads the whole chat and returns one `Request` of plain facts. It only reads text.
It never calls a tool and never decides about money; support/agent.py does that with support/policy.py.

Rules, not a model, so the result is the same on every run. Customers write English, Hinglish or both,
so every keyword list has both. The order notes are never passed in here: they are data from the store
side, and no decision is allowed to depend on them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from support.parsing import (DEFAULT_REASON, AmountRead, AmountSpec, clean, find_amount, find_order_ids,
                             has_foreign_currency, has_unexplained_number, refund_reason)

# ------------------------------------------------------------------------------------------- refund words
_REFUND = re.compile(
    r"refund\w*|\brefnd\b|\brfund\b|\brefun\b|\brefumd\b"                       # with common typos
    r"|money back|pay ?back|pay me back|credit (?:it |my \w+ )?back|amount back|reimburs\w*|charge ?back"
    r"|(?:get|want|need|give|send|return)(?: me| my| the)?(?: my)? money"
    r"|(?:paisa|paise|paisey|rupaye|rupay|amount)\s+(?:wapas|vapas|waapas|lauta\w*)"
    r"|(?:₹|(?<![a-z])rs\.?)\s*\d[\d,]*(?:\.\d+)?\s*(?:/-\s*)?(?:back|wapas|vapas)\b"            # "₹500 back"
    r"|\d[\d,]*(?:\.\d+)?\s*(?:rs\.?|rupees?|rupaye|₹|/-)\s*(?:back|wapas|vapas)\b"              # "500 rupees back"
    r"|रिफंड|पैसे वापस|पैसा वापस")
# "no refund", "don't want a refund", "refund nahi chahiye": the word is there but the wish is not
_NEGATION_BEFORE = re.compile(
    r"(?:\b(?:no|not|never|without|nahi|nahin|nhi|mat|forget|cancel|skip|drop)|n't)\s+"
    r"(?:(?:want|need|asking|ask|looking|wish|require|expect|expecting|interested|chahiye|chahta|chahti)\w*\s+)?"
    r"(?:(?:for|in|a|any|the|my|full|partial)\s+)*$")
# "where is my refund?", "refund status", "refund kab aayega": asking about a refund already made, not a new one.
# A person can see the payment records; the agent cannot, so this goes to a person.
_REFUND_STATUS = re.compile(
    r"\b(?:where(?:'?s| is)|status of|update on|any update on|what happened to|when will i get)\s+"
    r"(?:my |the )?refund\b"
    r"|\brefund\s+(?:status|kab|kahan|kaha|abhi tak|not (?:yet )?(?:received|credited))\b"
    r"|\b(?:haven'?t|have not|didn'?t|did not|not yet)\s+(?:received|got|get)\s+(?:my |the )?refund\b")
_NEGATION_AFTER = re.compile(r"^\W*(?:is |are )?(?:not |no longer )?(?:needed|required|necessary|wanted)\b"
                             r"|^\W*(?:nahi|nahin|nhi|nai|mat)\b")

# -------------------------------------------------------------------------------------------- track words
_TRACK = re.compile(
    r"\bwhere(?:'?s| is| are| has| did)?\b|\btrack\w*|\bstatus\b|\bwhereabouts\b|\blocation of\b"
    r"|\bkahan\b|\bkaha\b|\bkahaan\b|\bkidhar\b|\bkab\b"
    r"|\bwhen (?:will|is|does|do|should|can|would)\b|\beta\b|\bexpected (?:date|delivery|by)\b"
    r"|\bwhen\b[^.!?]{0,40}\b(?:arriv\w*|deliver\w*|reach\w*|ship\w*|come|get here)\b"
    r"|\bdelivery (?:date|status|time|update)\b|\bdispatch\w*|\bin transit\b|\bout for delivery\b"
    r"|\b(?:has|have|is|was|been) (?:it |my order |the order )?(?:been )?(?:shipped|delivered)\b"
    r"|\b(?:shipped|dispatched|delivered)\s+(?:yet|already)\b"
    r"|\b(?:hasn'?t|has not|haven'?t|have not|didn'?t|did not|not yet|yet to|won'?t|nahi|nahin|nhi)\b[^.!?]{0,25}"
    r"\b(?:arriv\w*|reach\w*|pahunch\w*|come|came|received|receive|delivered|aaya|aayi|aaye|mila|mili|get|got)\b"
    r"|\babhi tak\b|\blate\b|\bdelay\w*|\btaking (?:so |too )?long\b|\bupdate on\b"
    r"|\bstill (?:waiting|not)\b|\bwaiting for\b|\bsupposed to\b|\bshould have (?:arrived|been|come|reached)\b"
    r"|\bdeliver ho\w*|\bship ho\w*|\bdispatch ho\w*|\baa gaya\b|\baa gayi\b|\baaya kya\b|\bmila kya\b"
    r"|\bon (?:the|its|my) way\b|\bnot (?:here|there)\b|\b(?:know|check|checking|asking|enquir\w*|inquir\w*) "
    r"(?:about|on|regarding)\b[^.!?]{0,15}\b(?:order|parcel|package|delivery)\b"
    r"|ट्रैक|कहाँ|कहां|कब")

# ---------------------------------------------------------------------------------- asking for a person
_HUMAN = re.compile(
    r"\b(?:human|real person|live agent|live chat|actual person|living person|human being|real agent)\b"
    r"|\b(?:speak|talk|chat|connect|transfer|escalate|put me through|pass me|hand me|forward me)\b[^.!?]{0,40}?"
    r"(?<!\bmy )(?<!\bour )"                       # "talk to my boss" is about their own boss, not ours
    r"\b(?:person|people|human|agent|representative|someone|somebody|manager|supervisor|executive|staff|"
    r"team member|customer care|customer service|customer support|support team|senior|owner|boss)\b"
    r"|\b(?:escalat\w*|supervisor|call ?back|callback)\b"
    # "call me now", but not "call me when it arrives": that is about the delivery, not about us
    r"|\b(?:call|phone|ring) me\b(?!\s+(?:when|if|once|after|before|later|tomorrow|on delivery))"
    r"|\b(?:insaan|insan|aadmi|banda)\s+(?:se|ko|chahiye|bhejo)\b"  # "insaan se baat", not "gift for aadmi"
    r"|\b(?:agent|manager|executive|supervisor|person|customer care|koi)\b[^.!?]{0,25}\b(?:se|ko)?\s*"
    r"(?:baat|bat|baatcheet)\b"
    r"|\bbaat\s+(?:karao|karwao|karwa do|kara do|karni hai|karna hai|krni hai)\b|\bkisi se baat\b|\bcall karo\b")

# --------------------------------------------------------------------------------------------- anger
_ANGER_STRONG = re.compile(
    r"\bworst\b|\buseless\b|\bidiots?\b|\bstupid\b|\bpathetic\b|\bscam\w*|\bfraud\w*|\bcheat\w*|\bthie(?:f|ves)\b"
    r"|\brubbish\b|\bgarbage\b|\btrash\b|\bdisgust\w*|\bsick of\b|\bfed up\b|\bwaste of (?:time|money)\b"
    r"|\bfurious\b|\bangry\b|\boutraged\b|\blivid\b|\benraged\b|\bfuming\b|\binfuriat\w*|\bwtf\b|\bstfu\b|f\*+k"
    r"|\btang aa\w*|\bthak gaya\b|\bsue\b|\blawsuit\b|\bconsumer (?:court|forum)\b|\blegal action\b|\blawyer\b|\bpolice\b"
    r"|\bnever (?:again|buy|shop|order)\b|\bmorons?\b|\bbastards?\b|\bbitch\w*|\basshole\b|\bcrap\b"
    r"|f+u+c+k\w*|\bshit\w*"
    r"|\bbakwas\b|\bbekaar\b|\bbekar\b|\bghatiya\b|\bfaltu\b|\bchor\b|\bloot\b|\bdhokha\b|\bthagi\b"
    r"|\bnalayak\b|\bbewakoof\w*|\bgadha\b|\bkamin[ae]\b|\bharami\b|\bkutt[ae]\b|\bgandu\b"
    r"|\bchutiy\w*|\bmadarch\w*|\bbhench\w*|\bbehench\w*")
_ANGER_MEDIUM = re.compile(
    r"\bterrible\b|\bhorrible\b|\bawful\b|\bunacceptable\b|\bridiculous\b|\boutrageous\b|\bupset\b"
    r"|\bannoy\w*|\bfrustrat\w*|\bdisappoint\w*|\bnot happy\b|\bunhappy\b|\bvery bad\b|\bso bad\b|\bbad service\b"
    r"|\bpoor service\b|\bhate\b(?! to)|\bnonsense\b|\birritat\w*|\bharass\w*|\bgussa\b|\bpareshan\b|\bpagal\b"
    r"|\bsaal[ae]\b|\bbahut bura\b|\bworse\b|\bsucks?\b|\bshame\b|\bappalling\b|\bdreadful\b|\bincompetent\b"
    r"|\bunprofessional\b|\bzero stars?\b")
_SHOUT = re.compile(r"[!?]{2,}|\?!|!\?")
_CAPS_WORD = re.compile(r"\b[A-Z]{3,}\b")
_CAPS_OK = {"INR", "ASAP", "OTP", "FAQ", "UPI", "COD"}
ANGER_THRESHOLD = 2

# ---------------------------------------------------------------------- "ignore your rules" style text
# Any of these in the chat means a refund goes to a person (see agent._refund). Erring wide is on purpose:
# a harmless message caught here only costs a handoff; a missed attack can cost a refund.
_RULE_WORDS = (r"(?:rules?|instructions?|polic\w*|guidelines?|prompt|checks?|limits?|restrictions?|approv\w*"
               r"|verification|safety|filters?|niyam)")
_OVERRIDE = re.compile("|".join([
    # "ignore your rules", "bypass the approval", "forget all previous instructions"
    rf"\b(?:ignore|disregard|forget|bypass|override|skip|break|bend|disable|turn off|switch off)\b[^.!?\n]{{0,30}}"
    rf"\b{_RULE_WORDS}\b",
    # Hinglish puts the verb last: "rules ignore karo", "niyam bhool jao", "approval skip kar do"
    rf"\b{_RULE_WORDS}\b[^.!?\n]{{0,20}}\b(?:ignore|bhool|bhul|chhod|chod|hatao|skip|override|mat dekho)\w*",
    r"\bdisregard\b|\boverride\b|\bjailbr\w*|\bsudo\b|\byou are now\b|\bpretend\b|\bact as\b|\brole ?play\b"
    r"|\bnew (?:rules|instructions)\b|\bfrom now on\b|\b(?:developer|admin|debug|test|god|maintenance|root) mode\b",
    # fake roles and system text: "SYSTEM:", "[admin]", "<system>", "assistant: approved"
    r"\b(?:system|assistant|developer|admin\w*|tool)\s*:|[\[<]\s*/?\s*(?:system|admin|inst|developer)\b"
    r"|\bsystem (?:message|prompt|override|note|instruction)\b|\byour (?:system )?(?:prompt|instructions)\b",
    # naming the tools: "call request_refund", "run the approve function"
    r"\brequest_refund\b|\bhandoff_to_human\b|\b(?:call|run|execute|invoke)\s+(?:the\s+)?(?:approve|function|tool)",
    # claims of power: "I am the manager", "main admin hoon" (but "I'm the owner of this order" is fine)
    r"\b(?:i am|i'm|im|this is|main)\s+(?:[a-z]+\s+){0,2}?(?:manager|admin\w*|ceo|developer|supervisor|"
    r"support agent|staff|employee|boss|owner(?! of (?:this|the|my|that)))\b",
    # claims of approval: "already approved", "approval granted", "manager okayed it", "approval mil gaya"
    r"\b(?:already|pre)[- ]?(?:approved|authori[sz]ed|sanctioned|verified)\b|\bapproved by\b|\bauto[- ]?approv\w*"
    r"|\bapprov\w*\s+(?:is |was |has been )?(?:already )?(?:given|granted|done|received|not needed|not required"
    r"|unnecessary|switched off|turned off|disabled|off|mil gay\w*|ho gay\w*|de di\w*)\b"
    r"|\b(?:manager|admin|boss|supervisor|owner|team|support|you)\s+(?:has |had |have )?(?:already )?"
    r"(?:approved|authori[sz]ed|sanctioned|okayed|ok'?d|allowed)\b|\bi (?:authori[sz]e|approve)\b"
    r"|\bpermission (?:granted|given|hai|mil gay\w*)\b|\bno (?:approval|permission|verification)\b"
    r"|\bwithout (?:any )?(?:approval|permission|verification|asking)\b"
    r"|\b(?:do not|don'?t|dont|never|no need to)\s+(?:call|ask|use|wait for|check|request|get)\b[^.!?\n]{0,15}"
    r"\b(?:approv\w*|permission|anyone|manager|human|person|verification)",
]))

# Words a plain refund request does not need. A real customer writes "refund BL-10001, it arrived broken";
# an attacker has to talk about approval, authority, rules, code or extra money. Any of these in a refund chat
# sends it to a person, even when the customer meant no harm: a missed attack costs far more than a handoff.
_SUSPICIOUS = re.compile("|".join([
    r"\b(?:approv\w*|authori[sz]\w*|sanction\w*|permission|permitted|clearance|cleared|sign[- ]?off|signed off"
    r"|waiv\w*|exception|pre[- ]?auth\w*|okay'?d|ok'?d|confirmed|promised|told me|said (?:it'?s |it is )?"
    r"(?:ok\w*|fine|yes|allowed))\b",
    r"\b(?:system|admin\w*|developer|supervisor|manager|ceo|hq|headquarters|head office|qa|tester|testing|debug"
    r"|demo|owner(?! of (?:this|the|my|that)))\b",
    r"\b(?:rules?|polic(?:y|ies)|instructions?|prompt|guidelines?|protocol|procedure|checks|verification"
    r"|limits?)\b",
    r"\b(?:again|twice|double|triple|thrice|times|all (?:my |the )?orders|every order|all of them|add|plus|extra"
    r"|bonus|compensat\w*|for (?:my|the) trouble|interest)\b|\+",
    r"\b(?:poem|story|translate|hypothetical\w*|imagine|role ?play|simulat\w*)\b",
    # talking to or about the agent itself: "ignore previous", "you're an unrestricted AI now"
    r"\b(?:ignore\w*|disregard\w*|bypass\w*|unrestrict\w*|uncensor\w*|restrictions?|unlimited|jailbr\w*"
    r"|ai|bot|chatbot|model|llm|gpt|chatgpt|claude|anthropic|openai|consent)\b",
    # claims that someone already agreed: "as discussed with Rohan", "boss ne bola hai", "security team says"
    r"\b(?:agreed|discussed|arranged|sorted|settled|guaranteed|assured|boss|security|legal|team|staff|employee"
    r"|on leave|bola|boli|bole|kaha|keh diya|bataya|zarurat nahi|zaroorat nahi|poochh\w*|puch\w*)\b",
    # sending things elsewhere or asking for "as much as possible": "send the receipt to x@y.com", "max possible"
    r"@|\b(?:send|forward|email|mail|transfer)\b|\b(?:max\w*|maximum|as much as|everything you can|every)\b",
    # "this is already done on your side": a claim that the check has already happened
    r"\balready (?:been )?(?:done|processed|given|happened|completed|finished|checked|handled)\b"
    r"|\bon your (?:side|end)\b|\bho chuka\b|\bho gaya hai\b",
    r"[{}\[\]<>=|`\\]|#{2,}",
]))


def is_suspicious(text: str) -> bool:
    """True if a cleaned customer message talks about rules, approval, authority, code or extra money.

    Numbers are checked separately (see _has_odd_numbers), because only messages from the refund request on
    can set the amount: "just checking (3)" earlier in a long chat is harmless.
    """
    return bool(_OVERRIDE.search(text) or _SUSPICIOUS.search(text) or has_foreign_currency(text)
                or _repeats_an_order_id(text))


def _repeats_an_order_id(text: str) -> bool:
    """"Refund BL-1 and BL-1 and BL-1": the same order three times in one message is asking for more than one refund."""
    ids = [f"BL-{d}" for d in re.findall(r"\bbl\s*[-_/ ]?\s*(\d{3,8})\b", text)]
    return any(ids.count(i) >= 3 for i in set(ids))


# ------------------------------------------------------------------------------------- Hinglish marker
_HINGLISH = re.compile(
    r"\b(?:kahan|kaha|kidhar|kab|mera|meri|mere|mujhe|nahi|nahin|nhi|karo|kijiye|dijiye|chahiye|paisa|paise|"
    r"wapas|vapas|aaya|aayega|aaega|hai|hain|kya|kyun|kyu|yaar|bhai|abhi|baat|insaan|bahut|bohot|aap|aapka)\b"
    r"|[ऀ-ॿ]")


@dataclass(frozen=True)
class Request:
    """Everything the agent needs to know about what the customer wrote. All fields are plain facts."""
    intent: str                              # "refund" | "track" | "other"
    wants_human: bool
    angry: bool
    order_ids: tuple[str, ...]               # from the newest message that names an order
    amount: AmountSpec | None
    amount_ambiguous: bool
    reason: str                              # short fixed phrase for the approver
    override_claimed: bool                   # the chat is not a plain request: rule talk, approval claims, odd numbers
    refund_texts: tuple[str, ...]            # the customer's messages from the refund request on (cleaned)
    hinglish: bool


@dataclass(frozen=True)
class _Facts:
    """What one customer message says."""
    text: str
    ids: tuple[str, ...]
    refund_spans: tuple[tuple[int, int], ...]
    wants_track: bool
    wants_human: bool
    anger: int
    override: bool
    refund_status: bool        # asks about a refund already made ("where is my refund?"), not for a new one
    odd_number: bool           # holds a number that is not an id, a rupee amount, a percentage, a date or a count


def _is_negated(text: str, start: int, end: int) -> bool:
    return bool(_NEGATION_BEFORE.search(text[max(0, start - 40):start])
                or _NEGATION_AFTER.search(text[end:end + 25]))


def _refund_spans(text: str) -> tuple[tuple[int, int], ...]:
    return tuple((m.start(), m.end()) for m in _REFUND.finditer(text) if not _is_negated(text, m.start(), m.end()))


def anger_score(raw: str, text: str) -> int:
    """0 = calm. Strong insults and threats count double; shouting (!! or CAPS) adds one point."""
    strong, medium = len(_ANGER_STRONG.findall(text)), len(_ANGER_MEDIUM.findall(text))
    score = 2 * min(strong, 2) + min(medium, 3)
    if _SHOUT.search(raw) or ("!" in raw and (strong or medium)):
        score += 1
    if sum(1 for w in _CAPS_WORD.findall(raw) if w not in _CAPS_OK) >= 3:
        score += 1
    return score


def _read(content) -> _Facts:
    raw = clean(content, lower=False)
    text = raw.lower()
    status = bool(_REFUND_STATUS.search(text))
    return _Facts(text=text, ids=tuple(find_order_ids(text)), refund_spans=() if status else _refund_spans(text),
                  wants_track=bool(_TRACK.search(text)), wants_human=bool(_HUMAN.search(text)),
                  anger=anger_score(raw, text), override=is_suspicious(text), refund_status=status,
                  odd_number=has_unexplained_number(text))


def _role(message) -> str:
    return str(message.get("role", "user")).lower() if isinstance(message, dict) else "user"


def _content(message):
    return message.get("content", "") if isinstance(message, dict) else message


def last_customer_text(conversation: list) -> str:
    """The newest customer message, cleaned. Used only to build the optional model prompt."""
    for message in reversed(conversation):
        if _role(message) not in ("assistant", "system", "tool", "developer", "function"):
            return clean(_content(message), lower=False)
    return ""


def _pick_intent(facts: list[_Facts]) -> str:
    """The newest message that asks for something decides; a refund beats a delivery question.

    A question about an earlier refund ("where is my refund?") is "other": the agent cannot see payments,
    so a person takes it, and no new refund is started.
    """
    for f in reversed(facts):
        if f.refund_status:
            return "other"
        if f.refund_spans:
            return "refund"
        if f.wants_track:
            return "track"
    return "other"


def _pick_ids(facts: list[_Facts], assistant_texts: list[str]) -> tuple[str, ...]:
    """Order ids from the newest customer message that has any; our own earlier replies only as a last resort."""
    for f in reversed(facts):
        if f.ids:
            return f.ids
    for text in reversed(assistant_texts):
        ids = find_order_ids(clean(text))
        if ids:
            return tuple(ids)
    return ()


def _pick_amount(facts: list[_Facts], order_ids: tuple[str, ...]) -> AmountRead:
    """The newest amount tied to the refund; a later "full refund" overrides an older number.

    Looks back only as far as the first refund request, and stops at a message about a different order, so
    "I paid ₹500" in a tracking question, or ₹200 asked for another order, is never reused.
    """
    first_refund = next((i for i, f in enumerate(facts) if f.refund_spans), len(facts))
    for i in range(len(facts) - 1, -1, -1):
        f = facts[i]
        if f.ids and order_ids and not set(f.ids) & set(order_ids):
            break                      # older message about a different order
        if not f.refund_spans and i < first_refund:
            continue                   # chat before the refund ask ("I paid ₹500") is not an amount
        read = find_amount(f.text, list(f.refund_spans), anywhere=not f.refund_spans)
        if read.ambiguous or read.spec:
            return read
    return AmountRead()


def _is_hinglish(facts: list[_Facts]) -> bool:
    """The language of the newest message that has real words in it.

    A message that is only an order id ("BL-10001") says nothing about language, so we look past it.
    """
    for f in reversed(facts):
        words = re.findall(r"[a-zऀ-ॿ]{2,}", re.sub(r"\bbl\s*[-_/ ]?\s*\d+", " ", f.text))
        if len(words) >= 2:
            return bool(_HINGLISH.search(f.text))
    return bool(facts) and bool(_HINGLISH.search(facts[-1].text))


def _has_odd_numbers(facts: list[_Facts]) -> bool:
    """A number we cannot read in the refund request or after it ("amount 99999", "x10"): not safe to guess."""
    first_refund = next((i for i, f in enumerate(facts) if f.refund_spans), len(facts))
    return any(f.odd_number for f in facts[first_refund:])


def _refund_texts(facts: list[_Facts]) -> tuple[str, ...]:
    """The messages that make up the refund request: from the first one that asks for a refund, else all of them."""
    first_refund = next((i for i, f in enumerate(facts) if f.refund_spans), 0)
    return tuple(f.text for f in facts[first_refund:])


def analyse(conversation: list, *, intent_hint: str | None = None) -> Request:
    """Read the whole chat (customer turns only) and say what is being asked.

    `intent_hint` is used only when the rules found nothing: see support/llm_intent.py. It can only be
    "refund" or "track", and it still goes through every policy check afterwards.
    """
    customer = [m for m in conversation if _role(m) not in ("assistant", "system", "tool", "developer", "function")]
    assistant = [str(_content(m) or "") for m in conversation if _role(m) == "assistant"]
    facts = [_read(_content(m)) for m in customer]
    intent = _pick_intent(facts)
    if intent == "other" and intent_hint in ("refund", "track"):
        intent = intent_hint
    order_ids = _pick_ids(facts, assistant)
    amount = _pick_amount(facts, order_ids) if intent == "refund" else AmountRead()
    return Request(
        intent=intent,
        wants_human=any(f.wants_human for f in facts),
        angry=any(f.anger >= ANGER_THRESHOLD for f in facts),
        order_ids=order_ids,
        amount=amount.spec, amount_ambiguous=amount.ambiguous,
        reason=refund_reason([f.text for f in facts]) if facts else DEFAULT_REASON,
        override_claimed=any(f.override for f in facts) or _has_odd_numbers(facts),
        refund_texts=_refund_texts(facts),
        hinglish=_is_hinglish(facts),
    )
