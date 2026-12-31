from __future__ import annotations

import threading

from engines.ai.research.platform.store import ResearchPlatformStore


def test_next_id_is_unique_under_concurrency(tmp_path):
    store = ResearchPlatformStore(tmp_path / "research.sqlite3")
    results: list[str] = []
    errors: list[Exception] = []
    lock = threading.Lock()

    def worker():
        try:
            got = [store.next_id("run", "VEDA-RUN-") for _ in range(10)]
            with lock:
                results.extend(got)
        except Exception as exc:  # pragma: no cover - failure capture
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert len(results) == 40
    assert len(set(results)) == 40


def test_try_acquire_lease_allows_only_one_owner(tmp_path):
    store = ResearchPlatformStore(tmp_path / "research.sqlite3")
    barrier = threading.Barrier(2)
    outcomes: list[bool] = []
    lock = threading.Lock()

    def attempt(owner):
        barrier.wait()
        ok = store.try_acquire_lease(
            "worker",
            owner_id=owner,
            now="2026-12-31T10:00:00Z",
            expires_at="2026-12-31T10:05:00Z",
        )
        with lock:
            outcomes.append(ok)

    t1 = threading.Thread(target=attempt, args=("A",))
    t2 = threading.Thread(target=attempt, args=("B",))
    t1.start(); t2.start(); t1.join(); t2.join()
    assert sorted(outcomes) == [False, True]

    winner = "A" if store.try_acquire_lease(
        "worker", owner_id="A", now="2026-12-31T10:01:00Z", expires_at="2026-12-31T10:06:00Z"
    ) else "B"
    assert winner in {"A", "B"}


def test_release_then_reacquire_lease(tmp_path):
    store = ResearchPlatformStore(tmp_path / "research.sqlite3")
    assert store.try_acquire_lease(
        "worker", owner_id="A", now="2026-12-31T10:00:00Z", expires_at="2026-12-31T10:05:00Z"
    ) is True
    assert store.try_acquire_lease(
        "worker", owner_id="B", now="2026-12-31T10:01:00Z", expires_at="2026-12-31T10:06:00Z"
    ) is False
    store.release_lease("worker", owner_id="A", released_at="2026-12-31T10:02:00Z")
    assert store.try_acquire_lease(
        "worker", owner_id="B", now="2026-12-31T10:03:00Z", expires_at="2026-12-31T10:08:00Z"
    ) is True
