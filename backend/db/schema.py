"""SQLAlchemy schema for Phase 1: auth, RSI Cross, saved screens, research.

Tables are split into PostgreSQL schemas:
  auth       : users, sessions, api_keys
  rsi_cross  : universe, cash_bars, futures_bars, futures_contracts,
               futures_snapshots, nifty_daily, meta, saved_screens
  research   : VEDA research-platform tables migrated from SQLite
  core       : reserved for the wider market/fundamentals/intelligence tables
"""
from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
    Double,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    text,
)

metadata = MetaData()

# ── auth ────────────────────────────────────────────────────────────────────
users = Table(
    "users",
    metadata,
    Column("id", Text, primary_key=True),
    Column("email", Text, nullable=False, unique=True),
    Column("password_hash", Text, nullable=False),
    Column("salt", Text, nullable=False),
    Column("role", Text, nullable=False, server_default="trader"),
    Column("active", Boolean, nullable=False, server_default=text("true")),
    Column("created_at", Text, nullable=False),
    schema="auth",
)
sessions = Table(
    "sessions",
    metadata,
    Column("token", Text, primary_key=True),
    Column("user_id", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("expires_at", Text, nullable=False),
    schema="auth",
)
Index("ix_auth_sessions_user_id", sessions.c.user_id)

api_keys = Table(
    "api_keys",
    metadata,
    Column("id", Text, primary_key=True),
    Column("user_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("key_prefix", Text, nullable=False),
    Column("key_hash", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("last_used_at", Text, nullable=True),
    Column("active", Boolean, nullable=False, server_default=text("true")),
    schema="auth",
)
Index("ix_auth_api_keys_user_id", api_keys.c.user_id)

# ── rsi_cross ───────────────────────────────────────────────────────────────
saved_screens = Table(
    "saved_screens",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("user_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("query_string", Text, nullable=False, server_default=""),
    Column("timeframe", Text, nullable=False, server_default="1D"),
    Column("created_at", Text, nullable=False),
    UniqueConstraint("user_id", "name", name="uq_saved_screens_user_name"),
    schema="rsi_cross",
)
Index("ix_saved_screens_user_created", saved_screens.c.user_id, saved_screens.c.created_at)

universe = Table(
    "universe",
    metadata,
    Column("symbol", Text, primary_key=True),
    Column("slug", Text),
    Column("sector", Text),
    Column("theme", Text),
    Column("industry", Text),
    Column("latest_expiry", Date),
    Column("lot_size", Double),
    Column("is_active", Boolean),
    schema="rsi_cross",
)

cash_bars = Table(
    "cash_bars",
    metadata,
    Column("symbol", Text, primary_key=True),
    Column("trade_date", Date, primary_key=True),
    Column("open", Double),
    Column("high", Double),
    Column("low", Double),
    Column("close", Double),
    Column("volume", Double),
    schema="rsi_cross",
)
Index("ix_cash_bars_trade_date", cash_bars.c.trade_date)

futures_bars = Table(
    "futures_bars",
    metadata,
    Column("symbol", Text, primary_key=True),
    Column("slug", Text),
    Column("trade_date", Date, primary_key=True),
    Column("open", Double, nullable=False),
    Column("high", Double, nullable=False),
    Column("low", Double, nullable=False),
    Column("close", Double, nullable=False),
    Column("close_unadjusted", Double),
    Column("volume", Double),
    Column("oi", Double),
    Column("lot_size", Double),
    Column("contract_expiry", Date),
    Column("roll", Boolean),
    Column("adj_factor", Double),
    schema="rsi_cross",
)
Index("ix_futures_bars_trade_date", futures_bars.c.trade_date)
Index("ix_futures_bars_slug", futures_bars.c.slug)

futures_contracts = Table(
    "futures_contracts",
    metadata,
    Column("symbol", Text, primary_key=True),
    Column("trade_date", Date, primary_key=True),
    Column("expiry_date", Date, primary_key=True),
    Column("open", Double, nullable=False),
    Column("high", Double, nullable=False),
    Column("low", Double, nullable=False),
    Column("close", Double, nullable=False),
    Column("volume", Double),
    Column("oi", Double),
    Column("oi_change", Double),
    Column("lot_size", Double),
    Column("schema_variant", Text),
    Column("source_file", Text),
    schema="rsi_cross",
)
Index("ix_futures_contracts_trade_date", futures_contracts.c.trade_date)
Index("ix_futures_contracts_expiry", futures_contracts.c.expiry_date)

futures_snapshots = Table(
    "futures_snapshots",
    metadata,
    Column("timeframe", Text, primary_key=True),
    Column("symbol", Text, primary_key=True),
    Column("slug", Text),
    Column("universe", Text),
    Column("sector", Text),
    Column("theme", Text),
    Column("date", Date),
    Column("close", Double),
    Column("change_1d_pct", Double),
    Column("change_5d_pct", Double),
    Column("volume", Double),
    Column("volume_change_pct", Double),
    Column("rsi", Double),
    Column("rsi_ma", Double),
    Column("rsi_gap", Double),
    Column("rsi_change", Double),
    Column("cross_up", Boolean),
    Column("cross_dn", Boolean),
    Column("signal", Text),
    Column("signal_key", Text),
    Column("trend", Text),
    Column("trend_key", Text),
    Column("last_cross", Text),
    Column("bars_since_cross", BigInteger),
    Column("oi", Double),
    Column("oi_change_pct", Double),
    Column("oi_roll", Boolean),
    Column("high_52w", Double),
    Column("low_52w", Double),
    Column("pos_52w", Double),
    Column("nifty_regime", Text),
    Column("nifty_close", Double),
    Column("nifty_sma200", Double),
    Column("bars_count", BigInteger),
    Column("live_used", Boolean),
    schema="rsi_cross",
)

nifty_daily = Table(
    "nifty_daily",
    metadata,
    Column("trade_date", Date, primary_key=True),
    Column("open", Double),
    Column("high", Double),
    Column("low", Double),
    Column("close", Double),
    Column("volume", Double),
    schema="rsi_cross",
)

meta = Table(
    "meta",
    metadata,
    Column("key", Text, primary_key=True),
    Column("value", Text),
    schema="rsi_cross",
)

# ── research ────────────────────────────────────────────────────────────────
# Columns not marked PK are nullable; payload/text columns are JSON strings.
_RESEARCH_TABLES: dict[str, list[tuple[str, str, bool]]] = {
    "counters": [("kind", "text", True), ("value", "int", False)],
    "empirical_case_audit": [
        ("audit_id", "text", True), ("case_id", "text", False), ("import_id", "text", False),
        ("action", "text", False), ("actor", "text", False), ("created_at", "text", False),
        ("payload", "text", False),
    ],
    "empirical_import_rows": [
        ("import_id", "text", True), ("row_number", "int", True), ("status", "text", False),
        ("severity", "text", False), ("payload", "text", False), ("validation", "text", False),
        ("case_id", "text", False),
    ],
    "empirical_imports": [
        ("import_id", "text", True), ("filename", "text", False), ("file_type", "text", False),
        ("content_fingerprint", "text", False), ("uploaded_at", "text", False),
        ("uploaded_by", "text", False), ("row_count", "int", False), ("mapping", "text", False),
        ("status", "text", False), ("summary", "text", False),
    ],
    "pred_cases": [
        ("case_id", "text", True), ("case_family", "text", False),
        ("independent_source_family", "text", False), ("case_class", "text", False),
        ("quality", "text", False), ("leakage_status", "text", False), ("payload", "text", False),
    ],
    "research_approvals": [
        ("approval_id", "text", True), ("candidate_id", "text", False), ("action", "text", False),
        ("status", "text", False), ("decided_at", "text", False), ("payload", "text", False),
    ],
    "research_candidates": [
        ("candidate_id", "text", True), ("domain_id", "text", False), ("mission_id", "text", False),
        ("run_id", "text", False), ("normalized_claim", "text", False), ("topic_key", "text", False),
        ("approval_status", "text", False), ("knowledge_zone", "text", False),
        ("novelty_status", "text", False), ("contradiction_status", "text", False),
        ("updated_at", "text", False), ("payload", "text", False),
    ],
    "research_conflicts": [
        ("conflict_id", "text", True), ("candidate_id", "text", False), ("conflict_type", "text", False),
        ("resolution_status", "text", False), ("created_at", "text", False), ("payload", "text", False),
    ],
    "research_core_knowledge": [
        ("core_id", "text", True), ("domain_id", "text", False), ("normalized_claim", "text", False),
        ("topic_key", "text", False), ("stance", "text", False), ("updated_at", "text", False),
        ("payload", "text", False), ("version_state", "text", False),
    ],
    "research_digests": [
        ("digest_id", "text", True), ("digest_type", "text", False), ("domain_id", "text", False),
        ("created_at", "text", False), ("payload", "text", False),
    ],
    "research_domains": [
        ("domain_id", "text", True), ("status", "text", False), ("updated_at", "text", False),
        ("payload", "text", False),
    ],
    "research_evidence": [
        ("evidence_id", "text", True), ("observation_id", "text", False), ("run_id", "text", False),
        ("mission_id", "text", False), ("domain_id", "text", False), ("created_at", "text", False),
        ("content_hash", "text", False), ("payload", "text", False),
    ],
    "research_index_sync": [
        ("index_sync_id", "text", True), ("promotion_id", "text", False), ("domain_id", "text", False),
        ("status", "text", False), ("created_at", "text", False), ("completed_at", "text", False),
        ("payload", "text", False),
    ],
    "research_ledger": [
        ("event_id", "text", True), ("timestamp", "text", False), ("event_type", "text", False),
        ("domain_id", "text", False), ("mission_id", "text", False), ("run_id", "text", False),
        ("candidate_id", "text", False), ("actor_type", "text", False), ("action", "text", False),
        ("payload", "text", False),
    ],
    "research_missions": [
        ("mission_id", "text", True), ("domain_id", "text", False), ("status", "text", False),
        ("priority", "text", False), ("schedule_id", "text", False),
        ("parent_candidate_id", "text", False), ("parent_mission_id", "text", False),
        ("created_at", "text", False), ("updated_at", "text", False), ("payload", "text", False),
    ],
    "research_observations": [
        ("observation_id", "text", True), ("run_id", "text", False), ("provider_id", "text", False),
        ("canonical_uri", "text", False), ("access_status", "text", False),
        ("retrieved_at", "text", False), ("content_hash", "text", False), ("payload", "text", False),
    ],
    "research_promotion_preflights": [
        ("preflight_id", "text", True), ("candidate_id", "text", False), ("domain_id", "text", False),
        ("status", "text", False), ("created_at", "text", False), ("payload", "text", False),
    ],
    "research_promotions": [
        ("promotion_id", "text", True), ("candidate_id", "text", False), ("domain_id", "text", False),
        ("status", "text", False), ("created_at", "text", False), ("completed_at", "text", False),
        ("payload", "text", False),
    ],
    "research_provider_state": [
        ("provider_id", "text", True), ("updated_at", "text", False), ("payload", "text", False),
    ],
    "research_rollbacks": [
        ("rollback_id", "text", True), ("promotion_id", "text", False), ("domain_id", "text", False),
        ("rolled_back_at", "text", False), ("payload", "text", False),
    ],
    "research_runs": [
        ("run_id", "text", True), ("mission_id", "text", False), ("domain_id", "text", False),
        ("status", "text", False), ("trigger_type", "text", False), ("started_at", "text", False),
        ("completed_at", "text", False), ("payload", "text", False),
    ],
    "research_runtime_state": [
        ("state_key", "text", True), ("updated_at", "text", False), ("payload", "text", False),
    ],
    "research_schedules": [
        ("schedule_id", "text", True), ("domain_id", "text", False), ("mission_id", "text", False),
        ("enabled", "int", False), ("next_run_at", "text", False), ("last_run_at", "text", False),
        ("updated_at", "text", False), ("payload", "text", False),
    ],
    "research_validations": [
        ("validation_id", "text", True), ("candidate_id", "text", False), ("validator", "text", False),
        ("status", "text", False), ("created_at", "text", False), ("payload", "text", False),
    ],
}

for _table_name, _cols in _RESEARCH_TABLES.items():
    Table(
        _table_name,
        metadata,
        *[
            Column(
                col_name,
                Integer if col_type == "int" else Text,
                primary_key=is_pk,
                nullable=not is_pk,
            )
            for col_name, col_type, is_pk in _cols
        ],
        schema="research",
    )

# PRED-001 durable persistence tables (engines/ai/orchestration/persistence.py).
Table(
    "pred_predictions",
    metadata,
    Column("prediction_id", Text, primary_key=True),
    Column("request_id", Text, nullable=False),
    Column("subject_id", Text, nullable=False),
    Column("domain", Text, nullable=False),
    Column("lock_state", Text, nullable=False),
    Column("prediction_state", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("payload", Text, nullable=False),
    UniqueConstraint("request_id", "subject_id", "domain", "prediction_state", name="uq_pred_idempotency"),
    schema="research",
)
Table(
    "pred_outcomes",
    metadata,
    Column("outcome_id", Text, primary_key=True),
    Column("prediction_id", Text, nullable=False),
    Column("subject_id", Text, nullable=False),
    Column("domain", Text, nullable=False),
    Column("verification_quality", Text, nullable=False),
    Column("recorded_at", Text, nullable=False),
    Column("payload", Text, nullable=False),
    schema="research",
)
Table(
    "pred_evaluations",
    metadata,
    Column("evaluation_id", Text, primary_key=True),
    Column("prediction_id", Text, nullable=False),
    Column("outcome_id", Text, nullable=False),
    Column("scoring_version", Text, nullable=False),
    Column("payload", Text, nullable=False),
    schema="research",
)
Table(
    "pred_domain_performance",
    metadata,
    Column("domain", Text, primary_key=True),
    Column("method_version", Text, primary_key=True),
    Column("payload", Text, nullable=False),
    schema="research",
)
Table(
    "pred_signal_performance",
    metadata,
    Column("signal_id", Text, primary_key=True),
    Column("signal_type", Text, primary_key=True),
    Column("domain", Text, primary_key=True),
    Column("method_version", Text, primary_key=True),
    Column("payload", Text, nullable=False),
    schema="research",
)
Table(
    "pred_audit_ledger",
    metadata,
    Column("event_id", Text, primary_key=True),
    Column("event_type", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("payload", Text, nullable=False),
    schema="research",
)
Table(
    "pred_human_evaluations",
    metadata,
    Column("evaluation_id", Text, primary_key=True),
    Column("benchmark_id", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("payload", Text, nullable=False),
    schema="research",
)

# ── core: processed CSV/Parquet dataset catalog ─────────────────────────────
dataset_catalog = Table(
    "dataset_catalog",
    metadata,
    Column("dataset_key", Text, primary_key=True),
    Column("relative_path", Text, nullable=False, unique=True),
    Column("format", Text, nullable=False),
    Column("table_name", Text, nullable=False),
    Column("columns_json", Text, nullable=False),
    Column("row_count", BigInteger, nullable=False, server_default="0"),
    Column("source_mtime_ns", BigInteger),
    Column("source_size", BigInteger),
    Column("synced_at", Text, nullable=False),
    Column("status", Text, nullable=False, server_default="OK"),
    Column("metadata_json", Text),
    schema="core",
)

stock_history = Table(
    "stock_history",
    metadata,
    Column("symbol", Text, nullable=False),
    Column("date", Text, nullable=False),
    Column("open", Double),
    Column("high", Double),
    Column("low", Double),
    Column("close", Double),
    Column("prev_close", Double),
    Column("volume", Double),
    Column("turnover", Double),
    Column("trades", Double),
    Column("isin", Text),
    Column("ca_info", Text),
    Index("idx_stock_history_symbol_date", "symbol", "date"),
    schema="core",
)

stock_history_catalog = Table(
    "stock_history_catalog",
    metadata,
    Column("symbol", Text, primary_key=True),
    Column("relative_path", Text, nullable=False),
    Column("columns_json", Text, nullable=False),
    Column("row_count", BigInteger, nullable=False, server_default="0"),
    Column("source_mtime_ns", BigInteger),
    Column("source_size", BigInteger),
    Column("synced_at", Text, nullable=False),
    Column("status", Text, nullable=False, server_default="OK"),
    Column("metadata_json", Text),
    schema="core",
)


def table_columns(schema: str, table: str) -> list[str]:
    return [c.name for c in metadata.tables[f"{schema}.{table}"].columns]
