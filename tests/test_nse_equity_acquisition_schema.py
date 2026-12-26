"""Raw bhavcopy schema must preserve full UDiFF fields (no silent column drop)."""

from __future__ import annotations

import pandas as pd
import pytest

from engines.acquisition import nse_equity_acquisition_engine as acq


def test_enforce_schema_preserves_optional_udiff_columns():
    df = pd.DataFrame([{
        "SYMBOL": "AAA", "SERIES": "EQ", "OPEN": 10, "HIGH": 11, "LOW": 9, "CLOSE": 10.5,
        "TOTTRDQTY": 1000, "PREVCLOSE": 10.0, "TOTTRDVAL": 10500, "TOTALTRADES": 50,
        "DELIV_QTY": 600, "DELIV_PER": 60.0, "TIMESTAMP": "24-Dec-2026", "ISIN": "INE000A01000",
    }])
    out = acq.enforce_schema(df)
    cols = list(out.columns)
    for c in ("SYMBOL", "SERIES", "CLOSE_PRICE", "TTL_TRD_QNTY", "TRADE_DATE",
              "PREV_CLOSE", "TURNOVER_LACS", "NO_OF_TRADES", "DELIV_QTY", "DELIV_PER", "ISIN"):
        assert c in cols
    assert "OPEN" not in cols and "TOTTRDVAL" not in cols  # renamed, not duplicated
    assert out.loc[0, "TURNOVER_LACS"] == 10500


def test_enforce_schema_still_rejects_missing_required_columns():
    df = pd.DataFrame([{"SYMBOL": "AAA", "SERIES": "EQ", "CLOSE_PRICE": 10.0}])
    with pytest.raises(ValueError, match="Missing columns"):
        acq.enforce_schema(df)
