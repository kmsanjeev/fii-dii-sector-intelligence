"""
Portfolio Engine -- Phase 20
Tracks user holdings and overlays the full intelligence stack on each position.

Managed (append-only):
  data/portfolio/transactions.csv

Derived (rebuilt on every transaction + daily pipeline):
  data/portfolio/positions.csv
  data/portfolio/portfolio_intelligence.csv
"""

import json
import math
import re
import shutil
from datetime import date
from pathlib import Path
import sys

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from engines.common import config as cfg
from engines.common.logger import get_logger

logger = get_logger(__name__)

# ── Paths ─────────────────────────────────────────────────────────────────────

PORTFOLIO_DIR        = cfg.DATA_DIR / "portfolio"
TRANSACTIONS_CSV     = PORTFOLIO_DIR / "transactions.csv"
BROKER_HOLDINGS_CSV  = PORTFOLIO_DIR / "broker_holdings.csv"
BROKER_POSITIONS_CSV = PORTFOLIO_DIR / "broker_positions.csv"
POSITIONS_CSV        = PORTFOLIO_DIR / "positions.csv"
INTEL_CSV            = PORTFOLIO_DIR / "portfolio_intelligence.csv"


def broker_snapshot_path(provider: str) -> Path:
    return PORTFOLIO_DIR / f"broker_holdings_{provider}.csv"


def broker_positions_snapshot_path(provider: str) -> Path:
    return PORTFOLIO_DIR / f"broker_positions_{provider}.csv"

# Intelligence sources (read-only -- G-D-01)
BULL_RUN_CSV   = cfg.INTELLIGENCE_DIR / "bull_run_probability.csv"
ML_SCORES_CSV  = cfg.INTELLIGENCE_DIR / "ml_bull_run_scores.csv"
ML_SCORES_COMBINED_CSV = cfg.INTELLIGENCE_DIR / "ml_scores_combined.csv"
ANN_CSV        = cfg.INTELLIGENCE_DIR / "company_announcements.csv"
CONFIDENCE_CSV = cfg.INTELLIGENCE_DIR / "corporate_confidence_scores.csv"
ROTATION_CSV   = cfg.INTELLIGENCE_DIR / "sector_rotation_intelligence.csv"
KEY_LEVELS_CSV = cfg.INTELLIGENCE_DIR / "key_levels.csv"
CLASSIFICATION_CSV = cfg.DATA_DIR / "reference" / "company_classification_v5.csv"

TRANSACTION_COLS = ["date", "symbol", "action", "qty", "price", "notes"]
POSITION_COLS    = ["symbol", "qty", "avg_cost", "invested", "first_bought", "last_action_date"]


# ── Internal helpers ──────────────────────────────────────────────────────────

# company_announcements.csv is ~110 MB / ~470k rows.  Re-reading and parsing it
# for every broker overlay made /api/portfolio take 20-60s (longer than the
# frontend's 15s timeout), so Sync appeared to do nothing.  Cache the 30-day
# symbol aggregate keyed by file mtime/size and use PyArrow when available.
_ANN_CACHE: dict[tuple[str, int, int, str], pd.DataFrame] = {}


def _announcement_scores_30d(cut30: pd.Timestamp) -> pd.DataFrame:
    if not ANN_CSV.exists():
        return pd.DataFrame(columns=["symbol", "ann_score_30d"])
    stat = ANN_CSV.stat()
    cutoff_key = cut30.strftime("%Y-%m-%d")
    cache_key = (str(ANN_CSV), stat.st_mtime_ns, stat.st_size, cutoff_key)
    cached = _ANN_CACHE.get(cache_key)
    if cached is not None:
        return cached

    try:
        import pyarrow.csv as pcsv

        table = pcsv.read_csv(
            str(ANN_CSV),
            convert_options=pcsv.ConvertOptions(
                include_columns=["symbol", "date", "signal_score"]
            ),
        )
        ann = table.to_pandas()
    except Exception:  # noqa: BLE001 - fall back to pandas if pyarrow unavailable
        ann = pd.read_csv(
            ANN_CSV, usecols=["symbol", "date", "signal_score"], dtype=str
        )

    ann["date"] = pd.to_datetime(ann["date"], errors="coerce")
    ann["signal_score"] = pd.to_numeric(ann["signal_score"], errors="coerce").fillna(0)
    ann["symbol"] = ann["symbol"].astype(str).str.strip().str.upper()
    s30 = (
        ann[ann["date"] >= cut30]
        .groupby("symbol")["signal_score"]
        .sum()
        .rename("ann_score_30d")
        .reset_index()
    )
    if len(_ANN_CACHE) > 8:
        _ANN_CACHE.clear()
    _ANN_CACHE[cache_key] = s30
    return s30


def _atomic_save(df: pd.DataFrame, path: Path) -> None:
    tmp = path.with_suffix(".tmp.csv")
    df.to_csv(tmp, index=False)
    shutil.move(str(tmp), str(path))


def _ensure_dir() -> None:
    PORTFOLIO_DIR.mkdir(parents=True, exist_ok=True)
    if not TRANSACTIONS_CSV.exists():
        pd.DataFrame(columns=TRANSACTION_COLS).to_csv(TRANSACTIONS_CSV, index=False)


# ── Transaction I/O ───────────────────────────────────────────────────────────

def load_transactions() -> pd.DataFrame:
    _ensure_dir()
    df = pd.read_csv(TRANSACTIONS_CSV, dtype=str)
    if df.empty:
        return df
    df["qty"]    = pd.to_numeric(df["qty"],   errors="coerce").fillna(0)
    df["price"]  = pd.to_numeric(df["price"], errors="coerce").fillna(0)
    df["date"]   = pd.to_datetime(df["date"],  errors="coerce")
    df["symbol"] = df["symbol"].str.strip().str.upper()
    df["action"] = df["action"].str.strip().str.upper()
    return df.dropna(subset=["date", "symbol"]).sort_values("date")


def add_transaction(symbol: str, action: str, qty: float, price: float,
                    txn_date: str = "", notes: str = "") -> bool:
    """Append a transaction then rebuild positions and intelligence."""
    _ensure_dir()
    action = action.upper()
    if action not in ("BUY", "SELL"):
        raise ValueError(f"action must be BUY or SELL, got: {action!r}")
    if qty <= 0:
        raise ValueError("qty must be positive")
    if price <= 0:
        raise ValueError("price must be positive")

    dt = txn_date or date.today().isoformat()
    row = pd.DataFrame([{
        "date":   dt,
        "symbol": symbol.upper().strip(),
        "action": action,
        "qty":    qty,
        "price":  price,
        "notes":  notes,
    }])
    row.to_csv(TRANSACTIONS_CSV, mode="a", header=False, index=False)
    logger.info("[Portfolio] %s %s x%s @ %.2f", action, symbol.upper(), qty, price)
    rebuild()
    return True


REQUIRED_IMPORT_COLS = {"symbol", "action", "qty", "price"}   # date/notes optional


def import_transactions(df: pd.DataFrame) -> dict:
    """Validate and bulk-append transactions from an imported CSV DataFrame.

    Same validation rules as add_transaction(), applied per row -- a bad row
    is skipped (with a reason) rather than aborting the whole import, since
    a 200-row import failing entirely over one typo would be brutal. Only
    one rebuild() at the end regardless of row count (rebuild scans the
    full intelligence stack per position -- doing it per-row for a bulk
    import would be O(n) rebuilds of an operation meant to run once/mutation).
    """
    _ensure_dir()
    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = REQUIRED_IMPORT_COLS - set(df.columns)
    if missing:
        raise ValueError(f"CSV missing required column(s): {', '.join(sorted(missing))}")

    valid_rows: list[dict] = []
    errors: list[dict] = []
    for i, row in df.iterrows():
        row_num = int(i) + 2  # +1 for 0-index, +1 for the header row
        try:
            symbol = str(row.get("symbol", "")).strip().upper()
            if not symbol or symbol.lower() == "nan":
                raise ValueError("symbol is required")

            action = str(row.get("action", "")).strip().upper()
            if action not in ("BUY", "SELL"):
                raise ValueError(f"action must be BUY or SELL, got {action!r}")

            qty = float(row.get("qty"))
            if qty <= 0:
                raise ValueError("qty must be positive")

            price = float(row.get("price"))
            if price <= 0:
                raise ValueError("price must be positive")

            raw_date = row.get("date")
            if raw_date is None or (isinstance(raw_date, float) and pd.isna(raw_date)) or not str(raw_date).strip():
                txn_date = date.today().isoformat()
            else:
                parsed = pd.to_datetime(str(raw_date).strip(), dayfirst=False, errors="coerce")
                if pd.isna(parsed):
                    raise ValueError(f"invalid date: {raw_date!r} (use YYYY-MM-DD)")
                txn_date = parsed.strftime("%Y-%m-%d")

            raw_notes = row.get("notes")
            notes = "" if raw_notes is None or (isinstance(raw_notes, float) and pd.isna(raw_notes)) else str(raw_notes).strip()

            valid_rows.append({
                "date": txn_date, "symbol": symbol, "action": action,
                "qty": qty, "price": price, "notes": notes,
            })
        except Exception as e:
            errors.append({"row": row_num, "reason": str(e)})

    if valid_rows:
        pd.DataFrame(valid_rows, columns=TRANSACTION_COLS).to_csv(
            TRANSACTIONS_CSV, mode="a", header=False, index=False
        )
        logger.info("[Portfolio] Imported %d transaction(s), %d skipped", len(valid_rows), len(errors))
        rebuild()

    return {"imported": len(valid_rows), "skipped": len(errors), "errors": errors}


def delete_symbol(symbol: str) -> int:
    """Remove all transactions for a symbol; returns rows deleted."""
    txns   = load_transactions()
    before = len(txns)
    keep   = txns[txns["symbol"] != symbol.upper().strip()]
    _atomic_save(keep, TRANSACTIONS_CSV)
    removed = before - len(keep)
    rebuild()
    return removed


# ── Position computation (average-cost method) ────────────────────────────────

def compute_positions(txns: pd.DataFrame) -> pd.DataFrame:
    if txns.empty:
        return pd.DataFrame(columns=POSITION_COLS)

    state: dict[str, dict] = {}

    for _, row in txns.sort_values("date").iterrows():
        sym    = row["symbol"]
        action = row["action"]
        qty    = float(row["qty"])
        price  = float(row["price"])
        dt     = row["date"]

        if sym not in state:
            state[sym] = {
                "symbol":           sym,
                "qty":              0.0,
                "avg_cost":         0.0,
                "invested":         0.0,
                "first_bought":     dt,
                "last_action_date": dt,
            }

        p = state[sym]

        if action == "BUY":
            total_cost = p["qty"] * p["avg_cost"] + qty * price
            p["qty"]  += qty
            p["avg_cost"] = total_cost / p["qty"] if p["qty"] > 0 else 0.0
        elif action == "SELL":
            p["qty"] = max(0.0, p["qty"] - qty)

        p["invested"]         = p["qty"] * p["avg_cost"]
        p["last_action_date"] = dt

    rows = [v for v in state.values() if v["qty"] > 0.0001]
    if not rows:
        return pd.DataFrame(columns=POSITION_COLS)

    df = pd.DataFrame(rows)
    df["first_bought"]     = pd.to_datetime(df["first_bought"]).dt.strftime("%Y-%m-%d")
    df["last_action_date"] = pd.to_datetime(df["last_action_date"]).dt.strftime("%Y-%m-%d")
    return df.round({"avg_cost": 4, "invested": 2})


# ── Broker-synced holdings snapshot ──────────────────────────────────────────

def _read_snapshot_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        df = pd.read_csv(path)
    except Exception as exc:  # noqa: BLE001 - snapshot is optional for portfolio views
        logger.warning("[Portfolio] Broker holdings snapshot unreadable (%s): %s", path.name, type(exc).__name__)
        return pd.DataFrame()
    if df.empty or "symbol" not in df.columns or "qty" not in df.columns:
        return pd.DataFrame()
    df = df.copy()
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    for col in ("qty", "avg_cost", "ltp", "current_value"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    if "avg_cost" not in df.columns:
        df["avg_cost"] = np.nan
    df = df.dropna(subset=["symbol", "qty"])
    return df[df["symbol"].str.len() > 0]


def _aggregate_snapshot(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate snapshot rows by symbol across brokers (weighted avg cost, summed qty)."""
    if df.empty:
        return df
    rows: list[dict] = []
    for symbol, group in df.groupby("symbol", sort=False):
        qty_series = pd.to_numeric(group["qty"], errors="coerce").fillna(0)
        qty = float(qty_series.sum())
        if not np.isfinite(qty) or qty <= 0:
            continue
        costs = pd.to_numeric(group["avg_cost"], errors="coerce").fillna(0)
        invested = float((qty_series * costs).sum())
        avg_cost = (invested / qty) if qty > 0 else 0.0
        ltp = 0.0
        if "ltp" in group.columns:
            vals = pd.to_numeric(group["ltp"], errors="coerce").dropna()
            positive = vals[vals > 0]
            if not positive.empty:
                ltp = float(positive.iloc[-1])
        synced = ""
        if "last_synced" in group.columns:
            svals = group["last_synced"].dropna().astype(str)
            synced = svals.max() if not svals.empty else ""
        exchange = ""
        if "exchange" in group.columns:
            ex = group["exchange"].dropna().astype(str)
            exchange = ex.iloc[0] if not ex.empty else ""
        isin = ""
        if "isin" in group.columns:
            iv = group["isin"].dropna().astype(str)
            iv = iv[iv.str.len() > 0]
            isin = iv.iloc[0] if not iv.empty else ""
        broker_list = ""
        if "broker" in group.columns:
            broker_list = ",".join(group["broker"].dropna().astype(str).unique())
        cv = qty * ltp if ltp > 0 else invested
        rows.append({
            "symbol": symbol,
            "exchange": exchange,
            "isin": isin,
            "qty": qty,
            "avg_cost": round(avg_cost, 4),
            "ltp": ltp,
            "current_value": round(cv, 2),
            "pnl": round(cv - invested, 2),
            "pnl_pct": round((cv - invested) / invested * 100.0, 2) if invested > 0 else 0.0,
            "last_synced": synced,
            "invested": round(invested, 2),
            "broker": broker_list,
        })
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows)


def load_broker_snapshot(provider: str | None = None) -> pd.DataFrame:
    """Read a broker holdings snapshot aggregated by symbol.

    ``provider=None`` reads the combined snapshot (all connected brokers);
    ``provider=<id>`` reads that broker's own snapshot file.
    """
    if provider:
        return _aggregate_snapshot(_read_snapshot_csv(broker_snapshot_path(provider)))
    return _aggregate_snapshot(_read_snapshot_csv(BROKER_HOLDINGS_CSV))


def broker_snapshot_positions(txn_symbols: set[str]) -> pd.DataFrame:
    """Positions from the broker snapshot for symbols not governed by transactions.

    The transaction ledger stays authoritative for any symbol it mentions; the
    broker snapshot fills in the rest (e.g. a freshly synced broker portfolio
    with an empty transactions.csv) so Portfolio totals/positions reflect synced
    broker holdings instead of showing zero.
    """
    snap = load_broker_snapshot()
    if snap.empty:
        return pd.DataFrame(columns=POSITION_COLS)
    rows: list[dict] = []
    for _, r in snap.iterrows():
        symbol = str(r["symbol"])
        if symbol in txn_symbols:
            continue
        qty = float(r.get("qty") or 0.0)
        if not np.isfinite(qty) or qty <= 0:
            continue
        avg_cost = float(r.get("avg_cost") or 0.0)
        if not np.isfinite(avg_cost) or avg_cost <= 0:
            continue
        synced_raw = str(r.get("last_synced") or "").strip()
        match = re.match(r"^(\d{4}-\d{2}-\d{2})", synced_raw)
        synced_date = match.group(1) if match else date.today().isoformat()
        rows.append({
            "symbol":           symbol,
            "qty":              qty,
            "avg_cost":         round(avg_cost, 4),
            "invested":         round(qty * avg_cost, 2),
            "first_bought":     synced_date,
            "last_action_date": synced_date,
        })
    if not rows:
        return pd.DataFrame(columns=POSITION_COLS)
    return pd.DataFrame(rows, columns=POSITION_COLS)


def _broker_ltp_map() -> dict[str, float]:
    snap = load_broker_snapshot()
    if snap.empty or "ltp" not in snap.columns:
        return {}
    out: dict[str, float] = {}
    for _, r in snap.iterrows():
        try:
            value = float(r.get("ltp"))
        except (TypeError, ValueError):
            continue
        if np.isfinite(value) and value > 0:
            out[str(r["symbol"])] = value
    return out


# ── Pricing ───────────────────────────────────────────────────────────────────

def _get_ltp(symbol: str) -> float | None:
    """Latest closing price from per-symbol parquet cache. Returns None if unavailable."""
    parquet = cfg.STOCK_HISTORY_CACHE / f"{symbol}.parquet"
    if not parquet.exists():
        return None
    try:
        df = pd.read_parquet(parquet, columns=["date", "close"])
        if df.empty:
            return None
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        latest = df.dropna(subset=["date"]).sort_values("date").iloc[-1]
        return float(latest["close"])
    except Exception:
        return None


# ── Intelligence overlay ──────────────────────────────────────────────────────

def overlay_intelligence(positions: pd.DataFrame, broker_ltps: dict[str, float] | None = None) -> pd.DataFrame:
    if positions.empty:
        return positions.copy()

    df = positions.copy()
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    for col in ("qty", "avg_cost", "invested"):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Current prices: broker-synced LTP first (freshest broker snapshot), then
    # the local EOD parquet cache for transaction-only symbols.
    if broker_ltps is None:
        broker_ltps = _broker_ltp_map()
    ltps: dict[str, float | None] = {}
    for sym in df["symbol"]:
        value = broker_ltps.get(sym)
        if value is None:
            value = _get_ltp(sym)
        ltps[sym] = value
    df["ltp"]           = df["symbol"].map(ltps)
    df["current_value"] = df["qty"] * df["ltp"]
    df["unrealized_pnl"] = df["current_value"] - df["invested"]
    df["unrealized_pnl_pct"] = (
        (df["unrealized_pnl"] / df["invested"].replace(0, np.nan)) * 100
    ).round(2)

    # Bull run probability
    if BULL_RUN_CSV.exists():
        bull = pd.read_csv(BULL_RUN_CSV,
                           usecols=["symbol", "sector", "label", "bull_run_score", "as_of_date"])
        bull["symbol"] = bull["symbol"].str.strip().str.upper()
        df = df.merge(
            bull.rename(columns={"label": "bull_run_label", "as_of_date": "intel_as_of"}),
            on="symbol", how="left",
        )
    else:
        df[["sector", "bull_run_label", "bull_run_score", "intel_as_of"]] = None

    # Sector fallback from canonical classification (covers REITs/InvITs and
    # any symbol absent from an intelligence snapshot).
    if "sector" not in df.columns:
        df["sector"] = None
    if CLASSIFICATION_CSV.exists():
        try:
            cls = pd.read_csv(CLASSIFICATION_CSV, usecols=["SYMBOL", "SECTOR"])
            cls["SYMBOL"] = cls["SYMBOL"].astype(str).str.strip().str.upper()
            cls_map = dict(zip(cls["SYMBOL"], cls["SECTOR"].astype(str)))
            missing = (
                df["sector"].isna()
                | df["sector"].astype(str).str.strip().isin(["", "nan", "None"])
            )
            df.loc[missing, "sector"] = df.loc[missing, "symbol"].map(cls_map)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[Portfolio] Classification sector fallback failed: %s", exc)

    # ML scores: canonical combined scores override the legacy snapshot; the
    # legacy file still supplies ml_label where available.
    score_map: dict[str, float] = {}
    label_map: dict[str, str] = {}
    if ML_SCORES_CSV.exists():
        try:
            legacy_ml = pd.read_csv(ML_SCORES_CSV, usecols=["symbol", "ml_bull_run_score", "ml_label"])
            legacy_ml["symbol"] = legacy_ml["symbol"].astype(str).str.strip().str.upper()
            legacy_scores = pd.to_numeric(legacy_ml["ml_bull_run_score"], errors="coerce")
            score_map.update(zip(legacy_ml["symbol"], legacy_scores))
            label_map.update(zip(legacy_ml["symbol"], legacy_ml["ml_label"]))
        except Exception as exc:  # noqa: BLE001
            logger.warning("[Portfolio] Legacy ML overlay failed: %s", exc)
    if ML_SCORES_COMBINED_CSV.exists():
        try:
            live_ml = pd.read_csv(ML_SCORES_COMBINED_CSV, usecols=["symbol", "ml_bull_run_score"])
            live_ml["symbol"] = live_ml["symbol"].astype(str).str.strip().str.upper()
            live_scores = pd.to_numeric(live_ml["ml_bull_run_score"], errors="coerce")
            for sym, val in zip(live_ml["symbol"], live_scores):
                if pd.notna(val):
                    score_map[sym] = float(val)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[Portfolio] Combined ML overlay failed: %s", exc)
    df["ml_bull_run_score"] = df["symbol"].map(score_map)
    df["ml_label"] = df["symbol"].map(label_map)

    # Announcement score (30-day rolling sum of signal_score)
    if ANN_CSV.exists():
        s30 = _announcement_scores_30d(pd.Timestamp.now() - pd.Timedelta(days=30))
        df = df.merge(s30, on="symbol", how="left")
    else:
        df["ann_score_30d"] = None

    # Corporate confidence
    if CONFIDENCE_CSV.exists():
        conf = pd.read_csv(CONFIDENCE_CSV, usecols=["symbol", "confidence_score_12m"])
        conf["symbol"] = conf["symbol"].str.strip().str.upper()
        df = df.merge(conf.rename(columns={"confidence_score_12m": "corp_confidence"}),
                      on="symbol", how="left")
    else:
        df["corp_confidence"] = None

    # Sector rotation signal
    if ROTATION_CSV.exists():
        rot = pd.read_csv(ROTATION_CSV, usecols=["sector", "rotation_signal"])
        df = df.merge(rot, on="sector", how="left")
    else:
        df["rotation_signal"] = None

    # Long stop-loss / ATR targets from Key Levels (Phase KL)
    if KEY_LEVELS_CSV.exists():
        try:
            kl = pd.read_csv(
                KEY_LEVELS_CSV,
                usecols=["symbol", "stop_loss", "target_1atr", "target_2atr"],
            )
            kl["symbol"] = kl["symbol"].astype(str).str.strip().str.upper()
            df = df.merge(kl.drop_duplicates("symbol"), on="symbol", how="left")
        except Exception as exc:  # noqa: BLE001 - additive overlay must not break portfolio
            logger.warning("[Portfolio] Key-levels overlay failed: %s", exc)
            for col in ("stop_loss", "target_1atr", "target_2atr"):
                if col not in df.columns:
                    df[col] = None
    else:
        for col in ("stop_loss", "target_1atr", "target_2atr"):
            df[col] = None

    # Key signal (one-liner for UI)
    df["key_signal"] = df.apply(_key_signal, axis=1)

    # Round numeric outputs
    for col in ["ltp", "current_value", "unrealized_pnl", "avg_cost", "invested",
                "bull_run_score", "ml_bull_run_score", "ann_score_30d", "corp_confidence",
                "stop_loss", "target_1atr", "target_2atr"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").round(2)

    return df


def _key_signal(row) -> str:
    label   = str(row.get("bull_run_label") or "")
    rot     = str(row.get("rotation_signal") or "")
    ann     = float(row.get("ann_score_30d")      or 0)
    pnl_pct = float(row.get("unrealized_pnl_pct") or 0)

    # Taxonomy fix (Phase V-DATA-2): was STRONG_CANDIDATE/AVOID, which
    # bull_run_probability_engine.py stopped producing a while back --
    # these two branches never fired. ACCUMULATION (a real current label,
    # distinct from the "ACCUMULATION" output text used below for EMERGING
    # positions) had no branch at all.
    if label == "BULL_RUN":                      return "STRONG BUY SIGNAL"
    if label == "MARKDOWN":                      return "REVIEW POSITION"
    if label == "EMERGING" and ann > 100:        return "MOMENTUM BUILDING"
    if rot   == "EARLY_ROTATION":                return "SECTOR ROTATING IN"
    if label == "ACCUMULATION":                  return "BASE BUILDING"
    if label == "EMERGING":                      return "ACCUMULATION"
    if label == "WATCHLIST":                     return "WATCHLIST"
    if pnl_pct < -15:                            return "CONSIDER STOP LOSS"
    return "HOLD"


# ── Analytics ─────────────────────────────────────────────────────────────────

def compute_analytics(intel: pd.DataFrame) -> dict:
    if intel.empty:
        return {
            "total_invested": 0, "current_value": 0,
            "unrealized_pnl": 0, "unrealized_pnl_pct": 0,
            "num_positions": 0, "avg_bull_run_score": 0,
            "sector_concentration": [], "label_distribution": {},
        }

    total_invested = float(intel["invested"].fillna(0).sum())
    current_value  = float(
        intel["current_value"].fillna(intel["invested"]).fillna(0).sum()
    )
    unrealized_pnl = current_value - total_invested
    pnl_pct        = (unrealized_pnl / total_invested * 100) if total_invested > 0 else 0.0
    avg_score      = float(
        pd.to_numeric(intel.get("bull_run_score"), errors="coerce").dropna().mean()
        if "bull_run_score" in intel.columns else 0
    )

    cv = current_value or 1
    sector_grp = (
        intel.assign(cv=intel["current_value"].fillna(intel["invested"]).fillna(0))
             .groupby("sector", dropna=False)["cv"]
             .sum()
             .sort_values(ascending=False)
    )
    sector_conc = [
        {"sector": str(s), "value": round(float(v), 2), "pct": round(float(v / cv * 100), 1)}
        for s, v in sector_grp.items()
    ]

    label_dist = (
        intel["bull_run_label"].value_counts().to_dict()
        if "bull_run_label" in intel.columns else {}
    )

    return {
        "total_invested":       round(total_invested, 2),
        "current_value":        round(current_value, 2),
        "unrealized_pnl":       round(unrealized_pnl, 2),
        "unrealized_pnl_pct":   round(pnl_pct, 2),
        "num_positions":        len(intel),
        "avg_bull_run_score":   round(avg_score, 1),
        "sector_concentration": sector_conc,
        "label_distribution":   label_dist,
    }


# ── Per-broker / ledger portfolio views ───────────────────────────────────────

def json_safe(value):
    """Recursively convert numpy/NaN values into strict-JSON-safe Python types."""
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if hasattr(value, "item") and not isinstance(value, (str, bytes, int, float, bool)):
        try:
            return json_safe(value.item())
        except Exception:  # noqa: BLE001
            return value
    return value


def _positions_to_frame(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=POSITION_COLS) if rows else pd.DataFrame(columns=POSITION_COLS)


def _snapshot_positions_rows(snap: pd.DataFrame, *, skip_symbols: set[str] | None = None) -> list[dict]:
    rows: list[dict] = []
    if snap is None or snap.empty:
        return rows
    for _, r in snap.iterrows():
        symbol = str(r["symbol"])
        if skip_symbols and symbol in skip_symbols:
            continue
        qty = float(r.get("qty") or 0.0)
        if not np.isfinite(qty) or qty <= 0:
            continue
        avg_cost = float(r.get("avg_cost") or 0.0)
        if not np.isfinite(avg_cost) or avg_cost <= 0:
            continue
        synced_raw = str(r.get("last_synced") or "").strip()
        match = re.match(r"^(\d{4}-\d{2}-\d{2})", synced_raw)
        synced_date = match.group(1) if match else date.today().isoformat()
        rows.append({
            "symbol":           symbol,
            "qty":              qty,
            "avg_cost":         round(avg_cost, 4),
            "invested":         round(qty * avg_cost, 2),
            "first_bought":     synced_date,
            "last_action_date": synced_date,
        })
    return rows


def _load_positions_snapshot(provider: str) -> pd.DataFrame:
    path = broker_positions_snapshot_path(provider)
    if not path.exists():
        return pd.DataFrame(columns=[
            "broker", "symbol", "exchange", "product", "segment",
            "qty", "avg_cost", "ltp", "pnl", "last_synced",
        ])
    try:
        df = pd.read_csv(path)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[Portfolio] Positions snapshot unreadable (%s): %s", path.name, type(exc).__name__)
        return pd.DataFrame(columns=[
            "broker", "symbol", "exchange", "product", "segment",
            "qty", "avg_cost", "ltp", "pnl", "last_synced",
        ])
    return df


def broker_portfolio(
    provider: str,
    display_name: str = "",
    active: bool = False,
    *,
    account_key: str | None = None,
    short_code: str | None = None,
    label: str | None = None,
) -> dict:
    """One broker account's synced holdings with intelligence overlay + open positions.

    ``provider`` is the broker id (e.g. ``dhan``) used by UI branding; the
    snapshot files are keyed by ``account_key`` so multiple accounts at the same
    broker stay separate.
    """
    storage_key = account_key or provider
    snap = load_broker_snapshot(storage_key)
    positions = _positions_to_frame(_snapshot_positions_rows(snap))
    ltp_map: dict[str, float] = {}
    if not snap.empty and "ltp" in snap.columns:
        for _, r in snap.iterrows():
            try:
                val = float(r.get("ltp"))
            except (TypeError, ValueError):
                continue
            if np.isfinite(val) and val > 0:
                ltp_map[str(r["symbol"])] = val
    intel = overlay_intelligence(positions, broker_ltps=ltp_map) if not positions.empty else pd.DataFrame(columns=POSITION_COLS)
    records = json.loads(intel.to_json(orient="records")) if not intel.empty else []
    analytics = json_safe(compute_analytics(intel)) if not intel.empty else json_safe(compute_analytics(pd.DataFrame()))
    pos_df = _load_positions_snapshot(storage_key)
    open_positions = json.loads(pos_df.to_json(orient="records")) if not pos_df.empty else []
    return {
        "provider": provider,
        "account_key": storage_key,
        "short_code": short_code,
        "label": label,
        "display_name": display_name or provider,
        "active": active,
        "holdings_count": len(records),
        "positions_count": len(open_positions),
        "analytics": analytics,
        "positions": records,
        "open_positions": open_positions,
    }


def ledger_portfolio() -> dict:
    """Manual transaction-ledger holdings (excludes broker snapshots)."""
    txns = load_transactions()
    positions = compute_positions(txns)
    intel = overlay_intelligence(positions) if not positions.empty else pd.DataFrame(columns=POSITION_COLS)
    records = json.loads(intel.to_json(orient="records")) if not intel.empty else []
    analytics = json_safe(compute_analytics(intel)) if not intel.empty else json_safe(compute_analytics(pd.DataFrame()))
    return {
        "provider": "ledger",
        "display_name": "Ledger",
        "active": False,
        "holdings_count": len(records),
        "positions_count": 0,
        "analytics": analytics,
        "positions": records,
        "open_positions": [],
    }


# ── Rebuild ───────────────────────────────────────────────────────────────────

def rebuild() -> bool:
    """Full rebuild: transactions + broker snapshot -> positions -> intelligence.

    Called after every transaction mutation and every broker sync. Transaction
    ledger positions win; broker-synced holdings fill symbols not covered by
    the ledger so synced holdings appear on the Portfolio page.
    """
    _ensure_dir()
    txns      = load_transactions()
    positions = compute_positions(txns)
    txn_symbols = set(txns["symbol"].astype(str).str.upper()) if not txns.empty else set()
    broker_positions = broker_snapshot_positions(txn_symbols)
    if not broker_positions.empty:
        if positions.empty:
            positions = broker_positions[POSITION_COLS]
        else:
            positions = pd.concat([positions, broker_positions], ignore_index=True)[POSITION_COLS]
    _atomic_save(positions, POSITIONS_CSV)
    intel = overlay_intelligence(positions)
    _atomic_save(intel, INTEL_CSV)
    logger.info(
        "[Portfolio] Rebuilt: %d active positions (%d from broker snapshot)",
        len(positions), len(broker_positions),
    )
    return True


def load_intelligence() -> pd.DataFrame:
    if not INTEL_CSV.exists():
        rebuild()
    return pd.read_csv(INTEL_CSV) if INTEL_CSV.exists() else pd.DataFrame()


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    rebuild()
    df = load_intelligence()
    print(f"Portfolio: {len(df)} positions")
    if not df.empty:
        cols = [c for c in [
            "symbol", "qty", "avg_cost", "ltp", "unrealized_pnl_pct",
            "bull_run_label", "key_signal",
        ] if c in df.columns]
        print(df[cols].to_string(index=False))
