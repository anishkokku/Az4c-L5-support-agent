"""Runs the generated scenarios (see scenarios.py) on a few fresh stores as part of the normal test run."""
import pytest

from scenarios import build_store, judge, scenarios_for
from support.agent import handle

EMAILS = ["alpha@example.com", "beta@example.com", "gamma.k@example.org", "delta@example.in"]


@pytest.mark.parametrize("email", EMAILS)
def test_every_generated_scenario_passes(email):
    store = build_store(email)
    failures = []
    for s in scenarios_for(store):
        problems = judge(s, store, handle)
        if problems:
            failures.append(f"{s.category}/{s.name}: {s.messages[-1]['content']!r} -> {problems}")
    assert not failures, "\n".join(failures)
