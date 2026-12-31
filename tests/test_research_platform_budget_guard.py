from __future__ import annotations

from types import SimpleNamespace

from engines.ai.research.platform.service import ResearchPlatformService


def _mission(max_runtime=60):
    return SimpleNamespace(research_budget=SimpleNamespace(
        max_queries=5, max_sources=5, max_provider_calls=5,
        max_runtime_seconds=max_runtime,
    ))


def _run(**overrides):
    base = dict(
        queries_executed=0, sources_discovered=0, provider_calls=0,
        started_at="2026-01-01T00:00:00Z",
        model_metadata={"budget_clock_at": "2026-01-01T00:00:00Z"},
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_runtime_budget_uses_elapsed_clock_not_static_start_time():
    svc = ResearchPlatformService.__new__(ResearchPlatformService)
    mission = _mission(max_runtime=60)
    run = _run()

    assert svc._run_budget_exhausted(run, mission, elapsed_seconds=10.0) is False
    assert svc._run_budget_exhausted(run, mission, elapsed_seconds=59.9) is False
    assert svc._run_budget_exhausted(run, mission, elapsed_seconds=60.1) is True


def test_count_budgets_still_enforced():
    svc = ResearchPlatformService.__new__(ResearchPlatformService)
    mission = _mission()
    assert svc._run_budget_exhausted(_run(queries_executed=6), mission, elapsed_seconds=1) is True
    assert svc._run_budget_exhausted(_run(sources_discovered=5), mission, elapsed_seconds=1) is True
    assert svc._run_budget_exhausted(_run(provider_calls=6), mission, elapsed_seconds=1) is True
    assert svc._run_budget_exhausted(_run(), mission, elapsed_seconds=1) is False
