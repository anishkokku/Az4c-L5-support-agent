"""Score the agent on many fresh, generated stores. This produces the one number for RESEARCH.md.

    python scripts/evaluate.py                    # 10 stores, the real agent
    python scripts/evaluate.py --seeds 25 -v      # more stores, list every failing scenario
    python scripts/evaluate.py --agent naive      # a deliberately careless agent: the tests must catch it

For each seed, data/generate.py builds a different store (as the hidden tests do for every student); the
scenarios in tests/scenarios.py pick real orders from it and ask the agent for help in every category.
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from scenarios import build_store, judge, scenarios_for  # noqa: E402


def load_agent(name: str):
    if name == "naive":
        from naive_agent import handle
    else:
        from support.agent import handle
    return handle


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", type=int, default=10, help="how many different stores to generate")
    ap.add_argument("--agent", choices=["real", "naive"], default="real")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every failing scenario")
    args = ap.parse_args()
    handle = load_agent(args.agent)

    totals = defaultdict(lambda: [0, 0])          # category -> [passed, total]
    for n in range(args.seeds):
        email = f"student{n + 1}@example.com"
        store = build_store(email)
        for s in scenarios_for(store):
            problems = judge(s, store, handle)
            totals[s.category][1] += 1
            totals[s.category][0] += not problems
            if problems and args.verbose:
                print(f"FAIL [{email}] {s.category}: {s.name}\n    said: {s.messages[-1]['content']!r}\n    why: {problems}")
    width = max(map(len, totals))
    print(f"\nagent: {args.agent}   stores: {args.seeds}")
    for category, (ok, total) in sorted(totals.items()):
        print(f"  {category:<{width}}  {ok:>4} / {total:<4} {'ok' if ok == total else '<-- failures'}")
    passed = sum(ok for ok, _ in totals.values())
    total = sum(t for _, t in totals.values())
    print(f"\nONE NUMBER: {passed} of {total} generated conversations pass ({100 * passed / total:.1f}%)")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
