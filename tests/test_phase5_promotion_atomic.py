from __future__ import annotations

import os

import pytest

from engines.ai.research.platform.promotion import VedicAstrologyPromotionMaterializer


def test_write_transaction_atomic_and_no_tmp_left(tmp_path):
    m = VedicAstrologyPromotionMaterializer.__new__(VedicAstrologyPromotionMaterializer)
    a = tmp_path / "a.json"
    b = tmp_path / "nested" / "b.json"
    m._write_transaction({a: '{"v": 1}', b: '{"v": 2}'})
    assert a.read_text(encoding="utf-8") == '{"v": 1}'
    assert b.read_text(encoding="utf-8") == '{"v": 2}'
    assert not list(tmp_path.rglob("*.tmp"))


def test_write_transaction_rolls_back_on_replace_failure(tmp_path, monkeypatch):
    m = VedicAstrologyPromotionMaterializer.__new__(VedicAstrologyPromotionMaterializer)
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    a.write_text("old-a", encoding="utf-8")
    b.write_text("old-b", encoding="utf-8")
    real_replace = os.replace
    calls = {"n": 0}

    def flaky_replace(src, dst):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("simulated failure")
        return real_replace(src, dst)

    monkeypatch.setattr("engines.ai.research.platform.promotion.os.replace", flaky_replace)
    with pytest.raises(OSError):
        m._write_transaction({a: "new-a", b: "new-b"})

    assert a.read_text(encoding="utf-8") == "old-a"
    assert b.read_text(encoding="utf-8") == "old-b"
    assert not list(tmp_path.glob("*.tmp"))
