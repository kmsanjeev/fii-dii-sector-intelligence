from __future__ import annotations

import threading

from engines.ai.knowledge.review_service import KnowledgeReviewService
from engines.common import config as cfg


def _service(tmp_path):
    return KnowledgeReviewService(
        draft_dir=tmp_path / "drafts",
        approved_dir=tmp_path / "approved",
        approved_docs_path=tmp_path / "approved_docs.jsonl",
        unified_sync_callback=lambda **kwargs: {"ok": True},
    )


def test_concurrent_approvals_do_not_lose_docs(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "VEDA_KNOWLEDGE_MAX_FACTS", 6)
    monkeypatch.setattr(cfg, "VEDA_KNOWLEDGE_MAX_TAGS", 8)
    s1 = _service(tmp_path)
    s2 = _service(tmp_path)
    d1 = s1.create_draft(
        question="Explain banking sector liquidity.",
        answer="Banking liquidity improved. FII flows are positive. Credit growth is stable.",
        intent="SECTOR",
    )
    d2 = s2.create_draft(
        question="Explain IT sector demand.",
        answer="IT demand is recovering. Deal wins improved. Margins remain stable.",
        intent="SECTOR",
    )
    barrier = threading.Barrier(2)
    results = []
    errors = []
    lock = threading.Lock()

    def worker(service, draft):
        try:
            barrier.wait()
            res = service.approve(
                draft.draft_id, title=draft.title, summary=draft.summary,
                facts=draft.facts, tags=draft.tags,
            )
            with lock:
                results.append(res)
        except Exception as exc:  # pragma: no cover
            with lock:
                errors.append(exc)

    t1 = threading.Thread(target=worker, args=(s1, d1))
    t2 = threading.Thread(target=worker, args=(s2, d2))
    t1.start(); t2.start(); t1.join(); t2.join()

    assert errors == []
    assert len(results) == 2
    assert len(set(r["doc_id"] for r in results)) == 2
    lines = [line for line in (tmp_path / "approved_docs.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 2
    assert list((tmp_path / "approved").glob("*.json"))
    assert not list(tmp_path.glob("*.tmp"))
