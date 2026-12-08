"""Watch the agent work: prints every tool call it makes and what it says. Handy for the demo video.

    python scripts/demo.py                         # every conversation in tests/my_conversations.json
    python scripts/demo.py refund injection        # only conversations whose name contains one of these words
    python scripts/demo.py --say "Where is my order BL-12345?" --customer diya.iyer@example.com --approve yes
                                                   # one message of your own, on your generated data/orders.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from support.agent import handle  # noqa: E402
from support.tools import ToolBox  # noqa: E402


def show(title: str, messages: list[dict], tools: ToolBox, approve_answer: bool) -> None:
    reply = handle(messages, tools, tools.approver(approve_answer))
    print(f"\n=== {title}   (signed in: {tools.customer}, person would answer: {'yes' if approve_answer else 'no'})")
    for m in messages:
        print(f"  {m['role']:>9}: {m['content']}")
    for call in tools.calls:
        args = ", ".join(f"{k}={v!r}" for k, v in call["args"].items())
        print(f"  -> {call['tool']}({args})  =>  {summarise(call)}")
    print(f"  agent says: {reply['reply']}")


def summarise(call: dict) -> str:
    result = call["result"]
    if call["tool"] == "lookup_order":
        return "order found (not shown)" if "error" not in result else "order not found"
    return json.dumps(result, ensure_ascii=False)[:90]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("words", nargs="*", help="only conversations whose name contains one of these words")
    ap.add_argument("--say", help="one message of your own (uses data/orders.json)")
    ap.add_argument("--customer", help="signed-in customer email for --say")
    ap.add_argument("--approve", choices=["yes", "no"], default="yes", help="what the person answers to approve()")
    args = ap.parse_args()
    if args.say:
        if not args.customer:
            ap.error("--say needs --customer")
        tools = ToolBox.from_data(args.customer)
        show("your message", [{"role": "user", "content": args.say}], tools, args.approve == "yes")
        return
    data = json.loads((ROOT / "tests" / "my_conversations.json").read_text(encoding="utf-8"))
    for case in data["conversations"]:
        if args.words and not any(w in case["name"] for w in args.words):
            continue
        tools = ToolBox(data["orders"], data["policy"], case["customer"])
        show(case["name"], case["messages"], tools, case["approve"])


if __name__ == "__main__":
    main()
