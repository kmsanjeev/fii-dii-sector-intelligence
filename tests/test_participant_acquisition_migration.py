from __future__ import annotations

import math

import pandas as pd

from engines.common import config as cfg
from engines.participant import participant_acquisition_engine as pae


def test_paths_use_config_data_dir():
    expected = cfg.DATA_DIR / "historical" / "institutional"
    assert pae.HISTORICAL_DIR == expected
    assert pae.FNO_HISTORY.parent == expected
    assert pae.CASH_HISTORY.parent == expected
    assert pae.RECOVERY_QUEUE.parent == expected


def test_safe_float_does_not_silently_zero_invalid_values():
    assert pae._safe_float("1,234.5") == 1234.5
    assert math.isnan(pae._safe_float(""))
    assert math.isnan(pae._safe_float("bad"))
    assert math.isnan(pae._safe_float(None))
    assert math.isnan(pae._safe_float("nan"))


def test_unavailable_error_classification_is_narrow():
    assert pae._is_unavailable_error(RuntimeError("No data found for date")) is True
    assert pae._is_unavailable_error(RuntimeError("HTTP 404")) is True
    assert pae._is_unavailable_error(RuntimeError("data not available")) is True
    assert pae._is_unavailable_error(RuntimeError("NSE connection reset")) is False
    assert pae._is_unavailable_error(RuntimeError("service unavailable")) is False
    assert pae._is_unavailable_error(RuntimeError("nseindia timeout")) is False


def test_regime_handles_non_finite_score():
    assert pae._regime(float("nan")) == "UNKNOWN"


def test_fno_transient_nse_error_is_logged_not_treated_as_holiday(monkeypatch):
    engine = pae.ParticipantAcquisitionEngine.__new__(pae.ParticipantAcquisitionEngine)
    engine.failed_dates = []
    monkeypatch.setattr(cfg, "MAX_RETRIES", 1)
    monkeypatch.setattr(cfg, "RETRY_DELAY", 0)

    class FakeDerivatives:
        @staticmethod
        def participant_wise_open_interest(trade_date):
            raise RuntimeError("NSE connection reset")

    result = engine._fetch_fno_day(FakeDerivatives, "2026-01-02", "02-01-2026")
    assert result is None
    assert len(engine.failed_dates) == 1
    assert engine.failed_dates[0]["source"] == "fno"
    assert engine.failed_dates[0]["date"] == "2026-01-02"


def test_fno_explicit_no_data_is_not_logged_as_failure(monkeypatch):
    engine = pae.ParticipantAcquisitionEngine.__new__(pae.ParticipantAcquisitionEngine)
    engine.failed_dates = []
    monkeypatch.setattr(cfg, "MAX_RETRIES", 1)

    class FakeDerivatives:
        @staticmethod
        def participant_wise_open_interest(trade_date):
            raise RuntimeError("No data found for holiday")

    assert engine._fetch_fno_day(FakeDerivatives, "2026-01-26", "26-01-2026") is None
    assert engine.failed_dates == []


def test_recovery_queue_merges_existing_and_dedupes(tmp_path, monkeypatch):
    queue = tmp_path / "participant_recovery_queue.csv"
    pd.DataFrame([
        {"date": "2026-01-01", "source": "fno", "error": "old", "flagged_date": "2026-01-01"},
        {"date": "2026-01-02", "source": "fno", "error": "old", "flagged_date": "2026-01-02"},
    ]).to_csv(queue, index=False)
    monkeypatch.setattr(pae, "RECOVERY_QUEUE", queue)

    engine = pae.ParticipantAcquisitionEngine.__new__(pae.ParticipantAcquisitionEngine)
    engine.failed_dates = [
        {"date": "2026-01-02", "source": "fno", "error": "new"},
        {"date": "2026-01-03", "source": "cash", "error": "cash err"},
    ]
    engine._save_recovery_queue()

    out = pd.read_csv(queue).set_index(["date", "source"])
    assert ("2026-01-01", "fno") in out.index
    assert out.loc[("2026-01-02", "fno"), "error"] == "new"
    assert ("2026-01-03", "cash") in out.index
    assert len(out) == 3
    assert list(queue.parent.glob("*.tmp")) == []
