"""Regression tests for corporate-actions acquisition and derived adjustments.

Covers:
* Brotli decoding workaround (NSE br responses failing in requests/urllib3)
* fail-loud fetch behaviour so the pipeline cannot silently keep stale data
* authoritative current-year replacement (drops revised/stale rows)
* non-equity bonus schemes (NCRPS / preference shares / debentures) excluded
* BONUS_SPLIT price_impact/volume_adjustment flags
"""

from __future__ import annotations

import pandas as pd
import pytest
import requests

from engines.acquisition import nse_corporate_actions_acquisition_engine as ca
from engines.common.nselib_compat import disable_brotli


def _raw_frame(rows: list[dict]) -> pd.DataFrame:
    columns = [
        "symbol", "series", "ind", "faceVal", "subject", "exDate", "recDate",
        "bcStartDate", "bcEndDate", "ndStartDate", "comp", "isin",
        "ndEndDate", "caBroadcastDate",
    ]
    return pd.DataFrame(rows, columns=columns)


class TestBrotliCompat:
    def test_default_headers_no_longer_advertise_brotli(self):
        disable_brotli()
        utils = pytest.importorskip("requests.utils")
        headers = utils.default_headers()
        assert "br" not in headers.get("Accept-Encoding", "").lower()
        assert "gzip" in headers.get("Accept-Encoding", "").lower()
        # Idempotent: calling again must not wrap the wrapper repeatedly.
        wrapped = utils.default_headers
        disable_brotli()
        assert utils.default_headers is wrapped

    def test_new_session_inherits_no_brotli_header(self):
        disable_brotli()
        import requests as req

        session = req.Session()
        assert "br" not in session.headers.get("Accept-Encoding", "").lower()


class TestFetchYearFailLoud:
    def test_brotli_decode_error_raises_instead_of_empty(self, monkeypatch):
        calls: list[bool] = []
        monkeypatch.setattr(ca, "disable_brotli", lambda: calls.append(True))

        def failing_fetch(**kwargs):
            raise requests.exceptions.ContentDecodingError(
                "Received response with content-encoding: br, but failed to decode it."
            )

        monkeypatch.setattr(
            ca.capital_market, "corporate_actions_for_equity", failing_fetch
        )
        with pytest.raises(ca.CorporateActionsFetchError, match="2026 corporate actions fetch failed"):
            ca.fetch_year(2026)
        assert calls == [True]

    def test_empty_response_raises(self, monkeypatch):
        monkeypatch.setattr(ca, "disable_brotli", lambda: None)
        monkeypatch.setattr(
            ca.capital_market,
            "corporate_actions_for_equity",
            lambda **kwargs: pd.DataFrame(),
        )
        with pytest.raises(ca.CorporateActionsFetchError, match="returned no records"):
            ca.fetch_year(2026)

    def test_fetch_normalizes_columns(self, monkeypatch):
        monkeypatch.setattr(ca, "disable_brotli", lambda: None)
        raw = _raw_frame([
            {
                "symbol": "BOSCHLTD", "series": "EQ", "ind": "-", "faceVal": "2",
                "subject": "Bonus 3:1", "exDate": "23-Dec-2026", "recDate": "22-Dec-2026",
                "bcStartDate": "-", "bcEndDate": "-", "ndStartDate": "-",
                "comp": "Bosch Limited", "isin": "INE323A01026",
                "ndEndDate": "-", "caBroadcastDate": "-",
            }
        ])
        monkeypatch.setattr(
            ca.capital_market, "corporate_actions_for_equity", lambda **kwargs: raw
        )
        frame = ca.fetch_year(2026)
        assert list(frame.columns) == ca.EXPECTED_COLUMNS
        assert frame.iloc[0]["symbol"] == "BOSCHLTD"

    def test_main_exits_nonzero_on_fetch_failure(self, monkeypatch):
        def boom():
            raise ca.CorporateActionsFetchError("2026 corporate actions fetch failed")

        monkeypatch.setattr(ca, "incremental_update", boom)
        with pytest.raises(SystemExit) as exc:
            ca.main()
        assert exc.value.code == 1


class TestSaveYearReplace:
    def _patch_paths(self, monkeypatch, tmp_path):
        csv_path = tmp_path / "2026.csv"
        parquet_path = tmp_path / "2026.parquet"
        monkeypatch.setattr(ca, "year_csv_file", lambda year: csv_path)
        monkeypatch.setattr(ca, "year_parquet_file", lambda year: parquet_path)
        return csv_path, parquet_path

    def test_replace_drops_stale_revised_rows(self, monkeypatch, tmp_path):
        csv_path, parquet_path = self._patch_paths(monkeypatch, tmp_path)
        stale = _raw_frame([
            {
                "symbol": "TRENT", "series": "EQ", "ind": "-", "faceVal": "1",
                "subject": "Dividend - Rs 6 Per Share", "exDate": "12-Jun-2026",
                "recDate": "11-Jun-2026", "bcStartDate": "-", "bcEndDate": "-",
                "ndStartDate": "-", "comp": "Trent Limited", "isin": "INE849A01020",
                "ndEndDate": "-", "caBroadcastDate": "-",
            }
        ])
        stale.to_csv(csv_path, index=False)
        fresh = _raw_frame([
            {
                "symbol": "TRENT", "series": "EQ", "ind": "-", "faceVal": "1",
                "subject": "Dividend - Rs 4 Per Share", "exDate": "12-Jun-2026",
                "recDate": "11-Jun-2026", "bcStartDate": "-", "bcEndDate": "-",
                "ndStartDate": "-", "comp": "Trent Limited", "isin": "INE849A01020",
                "ndEndDate": "-", "caBroadcastDate": "-",
            },
            {
                "symbol": "BOSCHLTD", "series": "EQ", "ind": "-", "faceVal": "2",
                "subject": "Bonus 3:1", "exDate": "23-Dec-2026",
                "recDate": "22-Dec-2026", "bcStartDate": "-", "bcEndDate": "-",
                "ndStartDate": "-", "comp": "Bosch Limited", "isin": "INE323A01026",
                "ndEndDate": "-", "caBroadcastDate": "-",
            },
        ])

        ca.save_year(2026, fresh, replace=True)

        saved = pd.read_csv(csv_path, dtype=str)
        assert len(saved) == 2
        assert "Rs 6 Per Share" not in set(saved["subject"])
        assert set(saved["symbol"]) == {"BOSCHLTD", "TRENT"}
        assert parquet_path.exists()
        assert not csv_path.with_suffix(".csv.tmp").exists()
        assert not parquet_path.with_suffix(".parquet.tmp").exists()
        for row in saved.itertuples(index=False):
            ca.parse_adjustment_factor(row.subject)

    def test_default_merge_preserves_existing_rows(self, monkeypatch, tmp_path):
        csv_path, _ = self._patch_paths(monkeypatch, tmp_path)
        existing = _raw_frame([
            {
                "symbol": "OLDCO", "series": "EQ", "ind": "-", "faceVal": "10",
                "subject": "Dividend - Rs 1 Per Share", "exDate": "01-Jan-2026",
                "recDate": "-", "bcStartDate": "-", "bcEndDate": "-",
                "ndStartDate": "-", "comp": "Old Co", "isin": "INE000A01000",
                "ndEndDate": "-", "caBroadcastDate": "-",
            }
        ])
        existing.to_csv(csv_path, index=False)
        fresh = _raw_frame([
            {
                "symbol": "NEWCO", "series": "EQ", "ind": "-", "faceVal": "10",
                "subject": "Bonus 1:1", "exDate": "02-Jan-2026",
                "recDate": "-", "bcStartDate": "-", "bcEndDate": "-",
                "ndStartDate": "-", "comp": "New Co", "isin": "INE000A01001",
                "ndEndDate": "-", "caBroadcastDate": "-",
            }
        ])
        ca.save_year(2026, fresh, replace=False)
        saved = pd.read_csv(csv_path, dtype=str)
        assert set(saved["symbol"]) == {"OLDCO", "NEWCO"}


class TestAdjustmentFactorParsing:
    @pytest.mark.parametrize(
        ("subject", "expected_type", "expected_factor"),
        [
            ("Bonus 3:1", "BONUS", 0.25),
            ("Bonus 1:1", "BONUS", 0.5),
            ("Bonus 2:1", "BONUS", 1 / 3),
            (
                "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share",
                "SPLIT",
                0.2,
            ),
            (
                "Face Value Split (Sub-Division) - From Rs 5 /- Per Share To Re 1/- Per Share",
                "SPLIT",
                0.2,
            ),
            (
                "Bonus 1:1/Face Value Split (Sub-Division) - From Rs 10/- Per Share To Re 1/- Per Share",
                "BONUS_SPLIT",
                0.05,
            ),
            ("Dividend - Rs 10 Per Share", "DIVIDEND", None),
        ],
    )
    def test_equity_actions(self, subject, expected_type, expected_factor):
        adj_type, factor = ca.parse_adjustment_factor(subject)
        assert adj_type == expected_type
        if expected_factor is None:
            assert factor is None
        else:
            assert factor == pytest.approx(expected_factor)

    @pytest.mark.parametrize(
        "subject",
        [
            "Scheme Of Arrangement - Bonus Ncrps 46:1",
            "Scheme Of Arrangement - Bonus Ncrps 4:1",
            "Bonus Ncrps 1:116",
            "Bonus Preference Shares 21:1",
            "Scheme Of Arrangement - Bonus Debentures 6:1",
            "Scheme Of Arrangement - Bonus Debentures 1:1",
            "Annual General Meeting/Dividend Rs.3/- Per Share/Scheme Of Arrangement - Bonus Debentures 1:1 (Purpose Revised)",
        ],
    )
    def test_non_equity_bonus_schemes_are_not_adjusted(self, subject):
        adj_type, factor = ca.parse_adjustment_factor(subject)
        assert adj_type not in {"BONUS", "SPLIT", "BONUS_SPLIT"}
        assert factor is None


class TestLegacySplitAndComboParsing:
    """Pre-2016 NSE corporate-action subjects (backfilled 2026-12-25).

    Every case was cross-validated against raw bhavcopy ex-date/previous-day
    prices: 209/209 available events matched expected ratios with no >40%
    deviation.
    """

    @pytest.mark.parametrize(
        ("subject", "expected_factor"),
        [
            ("Fv Split Rs.10/- To Rs.2/", 0.2),
            ("Face Value Split From Rs.10/- To Rs.2/-", 0.2),
            ("Fv Split Rs.10/- To Re.1/", 0.1),
            ("Face Value Split From Rs.10/- To Re.1/-", 0.1),
            ("Face Value Split From Rs.10/- To Rs.5/-", 0.5),
            ("Fv Split Rs.10 To Rs.2", 0.2),
            ("Face Value Split From Rs.2/- To Re.1/-", 0.5),
            ("Face Value Split From Rs.5/- To Re.1/-", 0.2),
            ("Fv Split Rs.10 To Rs.5", 0.5),
            ("Face Value Split Rs.10/- To Re.1/- Per Share", 0.1),
            ("Fv Split Rs.10 To Re.1", 0.1),
            ("Agm/Fv Split Rs10 To Rs2", 0.2),
            ("Agm/Fv Split Rs.2 To Re.1", 0.5),
            ("Face Value Split Rs 10 To Rs 5", 0.5),
            ("Face Value Split From Rs. 10 To Rs. 2/-", 0.2),
            ("Face Value Split From Rs.10/- To Rs.6/-", 0.6),
            ("Fv Split-Rs.10/-To Rs.2/-", 0.2),
            ("Fv Split Rs.10/- To Re.2/", 0.2),
            ("Fv Split Rs.10/- To Re.1/Record Date Revised", 0.1),
            ("Fv Split Rs.10/- To Rs.2/Rd Date Revised", 0.2),
            ("Split-Rs.10tors.2/Div-60%Purpose Revised", 0.2),
            ("Face Value Split From Rs.10 To Re.1", 0.1),
            # Legacy SPLT/FRM wording (JSWSTEEL 2017, KARURVYSYA/SOLARINDS 2016).
            ("Fv Splt Frm Rs 10 To Re 1", 0.1),
            ("Fv Splt Frm Rs 10 To Rs 2", 0.2),
            (" Fv Splt Frm Rs 2 To Re 1", 0.5),
            ("Fv Splt Frm Rs 5 To Re 1", 0.2),
            ("Fv Split Rs.4/- To Re.1/-", 0.25),
            ("Fv Split Rs.6/- To Re.1/", 1 / 6),
            (
                "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share",
                0.2,
            ),
            (
                "Face Valus Split (Sub-Division) - From Rs 10/- Per To Rs 2/- Per Share",
                0.2,
            ),
            (
                "Dividend Rs.6/- Per Share And Face Value Split From Rs.2/- To Re.1/-",
                0.5,
            ),
            (
                "Interim Dividend Rs.3/- Per Share And Face Value Split From Rs.5/- To Rs.2/- (Purpose Revised)",
                0.4,
            ),
        ],
    )
    def test_legacy_split_wordings(self, subject, expected_factor):
        adj_type, factor = ca.parse_adjustment_factor(subject)
        assert adj_type == "SPLIT"
        assert factor == pytest.approx(expected_factor)

    @pytest.mark.parametrize(
        ("subject", "expected_factor"),
        [
            ("Bonus 1:2 And Face Value Split Rs.10/- To Rs.5/-", 1 / 3),
            ("Bonus - 1:1 And Face Value Split From Rs. 10 To Rs. 2", 0.1),
            ("Bonus 1:1 And Face Value Split From Rs.10/- To Rs.5/-", 0.25),
            ("Face Value Split From Rs.5/- To Re.1/- And Bonus 1:1", 0.1),
            ("Bonus 22:1 And Face Value Split From Rs.10/- To Re.1/-", 0.1 / 23),
            ("Annual General Meeting/Bonus 2:1/Face Value Split From Rs.10/- To Re.1/-", 0.1 / 3),
            ("Bonus 1:1 / Face Value Split From Rs.10/- To Re.1/-", 0.05),
            ("Bonus 1:1 / Face Value Split From 10/- To Face Value 2/-", 0.1),
            ("Bonus 1:1 / Face Value Split From Rs. 5/- To Re. 1/-", 0.1),
            ("Bonus 2:1 / Face Value Split From Rs. 5/- To Re. 1/-", 0.2 / 3),
            ("Bonus 1:1 And Face Value Split Rs.10/- To Rs.5/- Per Share", 0.25),
            (
                "Bonus 1:1/Face Value Split (Sub-Division) - From Rs 10/- Per Share To Re 1/- Per Share",
                0.05,
            ),
            (
                "Bonus 1 : 1 / Face Value Split From Rs 10/- Each To Rs 2/- Each",
                0.1,
            ),
        ],
    )
    def test_legacy_bonus_plus_split_wordings(self, subject, expected_factor):
        adj_type, factor = ca.parse_adjustment_factor(subject)
        assert adj_type == "BONUS_SPLIT"
        assert factor == pytest.approx(expected_factor)

    @pytest.mark.parametrize(
        "subject",
        [
            "Split Us 64 Into 2 Parts",
            "Bonus 1 Dvr : 10 Eq Share",
        ],
    )
    def test_non_ordinary_equity_schemes_are_not_adjusted(self, subject):
        adj_type, factor = ca.parse_adjustment_factor(subject)
        assert adj_type not in {"BONUS", "SPLIT", "BONUS_SPLIT"}
        assert factor is None


class TestDerivedRefresh:
    def test_refresh_derived_excludes_non_equity_and_flags_bonus_split(
        self, monkeypatch, tmp_path
    ):
        master_path = tmp_path / "master.csv"
        derived_path = tmp_path / "derived.csv"
        derived_parquet = tmp_path / "derived.parquet"
        rows = [
            ("TVSHLTD", "Scheme Of Arrangement - Bonus Ncrps 46:1", "08-Sep-2026"),
            ("TVSMOTOR", "Scheme Of Arrangement - Bonus Ncrps 4:1", "25-Aug-2025"),
            ("ZEEL", "Bonus Preference Shares 21:1", "03-Mar-2014"),
            ("NTPC", "Scheme Of Arrangement - Bonus Debentures 1:1", "20-Mar-2015"),
            ("BOSCHLTD", "Bonus 3:1", "23-Dec-2026"),
            ("BOSCHLTD", "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share", "23-Dec-2026"),
            ("SUNILHITEC", "Bonus 1:1/Face Value Split (Sub-Division) - From Rs 10/- Per Share To Re 1/- Per Share", "01-Dec-2016"),
        ]
        master = pd.DataFrame(
            rows, columns=["symbol", "subject", "exDate"]
        )
        master["isin"] = "INE000A01000"
        master.to_csv(master_path, index=False)
        monkeypatch.setattr(ca, "MASTER_CSV", master_path)
        monkeypatch.setattr(ca, "DERIVED_CSV", derived_path)
        monkeypatch.setattr(ca, "DERIVED_PARQUET", derived_parquet)
        monkeypatch.setattr(ca, "progress", lambda iterable, **kwargs: iterable)
        monkeypatch.setattr(ca, "WRITE_CSV", True)
        monkeypatch.setattr(ca, "WRITE_PARQUET", True)

        derived = ca.refresh_derived()

        by_key = {
            (r.symbol, r.subject): r
            for r in derived.itertuples(index=False)
        }
        for symbol, subject in [
            ("TVSHLTD", "Scheme Of Arrangement - Bonus Ncrps 46:1"),
            ("TVSMOTOR", "Scheme Of Arrangement - Bonus Ncrps 4:1"),
            ("ZEEL", "Bonus Preference Shares 21:1"),
            ("NTPC", "Scheme Of Arrangement - Bonus Debentures 1:1"),
        ]:
            row = by_key[(symbol, subject)]
            assert pd.isna(row.adjustment_type)
            assert pd.isna(row.adjustment_factor)
            assert bool(row.price_impact) is False

        bonus = by_key[("BOSCHLTD", "Bonus 3:1")]
        assert bonus.adjustment_type == "BONUS"
        assert bonus.adjustment_factor == pytest.approx(0.25)
        assert bool(bonus.price_impact) is True

        split = by_key[
            ("BOSCHLTD", "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share")
        ]
        assert split.adjustment_type == "SPLIT"
        assert split.adjustment_factor == pytest.approx(0.2)
        assert bool(split.price_impact) is True

        combo = by_key[
            ("SUNILHITEC", "Bonus 1:1/Face Value Split (Sub-Division) - From Rs 10/- Per Share To Re 1/- Per Share")
        ]
        assert combo.adjustment_type == "BONUS_SPLIT"
        assert combo.adjustment_factor == pytest.approx(0.05)
        assert bool(combo.price_impact) is True
        assert bool(combo.volume_adjustment) is True
        assert derived_path.exists()
        assert derived_parquet.exists()
