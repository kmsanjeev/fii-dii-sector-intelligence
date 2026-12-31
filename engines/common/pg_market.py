"""PostgreSQL schema for the governed raw/adjusted bhavcopy market store.

Schema: ``market`` (on the dedicated veda-postgres instance, port 5433).

Logical tables
--------------
market.schema_meta            schema version / migration metadata
market.migration_runs         one row per load/verification batch
market.source_file_catalog    one row per source CSV/Parquet file (lineage + idempotency)
market.equity_bhavcopy_raw    canonical raw NSE equity bhavcopy (partitioned yearly)
market.fno_bhavcopy_raw       canonical raw NSE F&O bhavcopy (partitioned yearly)
market.equity_bhavcopy_adjusted  canonical split/bonus-adjusted equity bhavcopy (partitioned yearly)

Partitions are created per year as ``<table>_pYYYY`` (RANGE on trade_date,
[YYYY-01-01, (YYYY+1)-01-01)); each parent has a ``<table>_default`` partition
until yearly partitions are attached. All three data tables carry
``source_file_id`` -> market.source_file_catalog for row-level lineage.

The canonical columns normalise the legacy NSE (<=2019) and modern (2020+)
bhavcopy schemas into one stable contract; the legacy-to-canonical mapping is
implemented by the migration loader (not by changing raw source files).
"""
from __future__ import annotations

from typing import Any

SCHEMA = "market"
SCHEMA_VERSION = "1.1.0"

PARTITIONED_TABLES = (
    "equity_bhavcopy_raw",
    "fno_bhavcopy_raw",
    "equity_bhavcopy_adjusted",
)

SECURITY_EVENT_TYPES = (
    ("LISTING", "New listing"),
    ("RELISTING", "Relisting after suspension/delisting"),
    ("DELISTING", "Delisting"),
    ("SUSPENSION", "Trading suspension"),
    ("RESUMPTION", "Trading resumption"),
    ("SYMBOL_CHANGE", "NSE/BSE symbol change"),
    ("NAME_CHANGE", "Company name change"),
    ("SERIES_CHANGE", "Trading series change (EQ/BE/BZ/T/TS)"),
    ("ISIN_CHANGE", "ISIN replaced for the same security/company"),
    ("MERGER", "Merger / amalgamation"),
    ("DEMERGER", "Demerger / spin-off"),
    ("SCHEME_OF_ARRANGEMENT", "Scheme of arrangement / restructuring"),
    ("TAKEOVER", "Takeover / open offer"),
    ("ACQUISITION", "Acquisition"),
    ("BUYBACK", "Buyback"),
    ("RIGHTS_ISSUE", "Rights issue"),
    ("BONUS", "Bonus issue"),
    ("SPLIT", "Face-value split / sub-division"),
    ("FACE_VALUE_CHANGE", "Face value change"),
    ("INSOLVENCY", "Insolvency / IBC proceeding"),
    ("OBSERVED", "Observed in an official master/list without exact event date yet"),
    ("OTHER", "Other corporate / security lifecycle event"),
)

_DDL: tuple[str, ...] = (
    "CREATE SCHEMA IF NOT EXISTS market",
    """
    CREATE TABLE IF NOT EXISTS market.schema_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS market.migration_runs (
        run_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        dataset TEXT NOT NULL CHECK (dataset IN (
            'equity_bhavcopy_raw', 'fno_bhavcopy_raw', 'equity_bhavcopy_adjusted'
        )),
        started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        finished_at TIMESTAMPTZ,
        status TEXT NOT NULL DEFAULT 'RUNNING' CHECK (status IN (
            'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED'
        )),
        files_total INTEGER,
        files_loaded INTEGER NOT NULL DEFAULT 0,
        files_failed INTEGER NOT NULL DEFAULT 0,
        rows_loaded BIGINT NOT NULL DEFAULT 0,
        filters JSONB NOT NULL DEFAULT '{}'::jsonb,
        notes TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS market.source_file_catalog (
        file_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        dataset TEXT NOT NULL CHECK (dataset IN (
            'equity_bhavcopy_raw', 'fno_bhavcopy_raw', 'equity_bhavcopy_adjusted'
        )),
        relative_path TEXT NOT NULL,
        format TEXT NOT NULL CHECK (format IN ('csv', 'parquet', 'csv.gz')),
        size_bytes BIGINT,
        mtime_utc TIMESTAMPTZ,
        sha256 TEXT,
        row_count BIGINT,
        min_trade_date DATE,
        max_trade_date DATE,
        status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN (
            'PENDING', 'LOADED', 'VERIFIED', 'FAILED', 'SKIPPED'
        )),
        error TEXT,
        migration_run_id BIGINT REFERENCES market.migration_runs(run_id) ON DELETE SET NULL,
        loaded_at TIMESTAMPTZ,
        verified_at TIMESTAMPTZ,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        UNIQUE (dataset, relative_path)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS market.equity_bhavcopy_raw (
        trade_date DATE NOT NULL,
        symbol TEXT NOT NULL,
        series TEXT NOT NULL,
        isin TEXT,
        open DOUBLE PRECISION,
        high DOUBLE PRECISION,
        low DOUBLE PRECISION,
        close DOUBLE PRECISION,
        last_price DOUBLE PRECISION,
        prev_close DOUBLE PRECISION,
        avg_price DOUBLE PRECISION,
        vwap DOUBLE PRECISION,
        volume BIGINT,
        turnover_inr DOUBLE PRECISION,
        trades BIGINT,
        delivery_qty BIGINT,
        delivery_pct DOUBLE PRECISION,
        source_file_id BIGINT NOT NULL REFERENCES market.source_file_catalog(file_id),
        PRIMARY KEY (trade_date, symbol, series)
    ) PARTITION BY RANGE (trade_date)
    """,
    """
    CREATE TABLE IF NOT EXISTS market.equity_bhavcopy_raw_default
    PARTITION OF market.equity_bhavcopy_raw DEFAULT
    """,
    """
    CREATE TABLE IF NOT EXISTS market.equity_bhavcopy_adjusted (
        trade_date DATE NOT NULL,
        symbol TEXT NOT NULL,
        series TEXT NOT NULL,
        isin TEXT,
        open DOUBLE PRECISION,
        high DOUBLE PRECISION,
        low DOUBLE PRECISION,
        close DOUBLE PRECISION,
        last_price DOUBLE PRECISION,
        prev_close DOUBLE PRECISION,
        avg_price DOUBLE PRECISION,
        vwap DOUBLE PRECISION,
        volume BIGINT,
        turnover_inr DOUBLE PRECISION,
        trades BIGINT,
        delivery_qty BIGINT,
        delivery_pct DOUBLE PRECISION,
        source_file_id BIGINT NOT NULL REFERENCES market.source_file_catalog(file_id),
        PRIMARY KEY (trade_date, symbol, series)
    ) PARTITION BY RANGE (trade_date)
    """,
    """
    CREATE TABLE IF NOT EXISTS market.equity_bhavcopy_adjusted_default
    PARTITION OF market.equity_bhavcopy_adjusted DEFAULT
    """,
    """
    CREATE TABLE IF NOT EXISTS market.fno_bhavcopy_raw (
        trade_date DATE NOT NULL,
        biz_date DATE,
        segment TEXT,
        source_name TEXT,
        instrument_type TEXT NOT NULL,
        instrument_class TEXT,
        instrument_id BIGINT,
        instrument_name TEXT,
        symbol TEXT NOT NULL,
        series TEXT,
        isin TEXT,
        expiry_date DATE,
        actual_expiry_date DATE,
        strike_price DOUBLE PRECISION,
        option_type TEXT,
        open DOUBLE PRECISION,
        high DOUBLE PRECISION,
        low DOUBLE PRECISION,
        close DOUBLE PRECISION,
        last_price DOUBLE PRECISION,
        prev_close DOUBLE PRECISION,
        underlying_price DOUBLE PRECISION,
        settle_price DOUBLE PRECISION,
        contracts BIGINT,
        trades BIGINT,
        volume BIGINT,
        turnover_inr DOUBLE PRECISION,
        open_interest BIGINT,
        change_in_oi BIGINT,
        lot_size BIGINT,
        session_id TEXT,
        remarks TEXT,
        extra JSONB NOT NULL DEFAULT '{}'::jsonb,
        source_file_id BIGINT NOT NULL REFERENCES market.source_file_catalog(file_id),
        source_row_num INTEGER NOT NULL
    ) PARTITION BY RANGE (trade_date)
    """,
    """
    CREATE TABLE IF NOT EXISTS market.fno_bhavcopy_raw_default
    PARTITION OF market.fno_bhavcopy_raw DEFAULT
    """,
    # ---- ISIN / security identity, lifecycle events, and evidence registry ----
    """
    CREATE TABLE IF NOT EXISTS market.evidence_documents (
        evidence_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        source_authority TEXT NOT NULL CHECK (source_authority IN (
            'NSE', 'BSE', 'SEBI', 'MCA', 'COMPANY', 'OTHER'
        )),
        source_type TEXT NOT NULL CHECK (source_type IN (
            'EXCHANGE_FILING', 'CORPORATE_ACTION', 'CIRCULAR', 'PRESS_RELEASE',
            'SCHEME', 'ANNUAL_REPORT', 'REGULATORY_ORDER', 'MASTER_LIST', 'OTHER'
        )),
        title TEXT NOT NULL,
        document_date DATE,
        source_url TEXT,
        local_path TEXT,
        sha256 TEXT,
        content_type TEXT,
        size_bytes BIGINT,
        captured_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        verified_at TIMESTAMPTZ,
        notes TEXT,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        CONSTRAINT evidence_documents_source_ref_uq UNIQUE (source_authority, source_url)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS market.security_event_types (
        code TEXT PRIMARY KEY,
        label TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS market.security_master (
        isin TEXT PRIMARY KEY CHECK (isin ~ '^IN[A-Z0-9]{10}$'),
        issuer_key TEXT,
        instrument_kind TEXT NOT NULL CHECK (instrument_kind IN (
            'EQUITY', 'ETF', 'REIT', 'INVIT', 'PREFERENCE', 'DEBT', 'DERIVATIVE', 'OTHER'
        )),
        company_name TEXT,
        current_symbol TEXT,
        current_series TEXT,
        exchange TEXT CHECK (exchange IN ('NSE', 'BSE', 'BOTH', 'OTHER')),
        listing_date DATE,
        delisting_date DATE,
        status TEXT NOT NULL DEFAULT 'UNKNOWN' CHECK (status IN (
            'ACTIVE', 'SUSPENDED', 'DELISTED', 'MERGED', 'ACQUIRED',
            'SCHEME', 'REPLACED', 'UNKNOWN'
        )),
        status_as_of DATE,
        evidence_id BIGINT REFERENCES market.evidence_documents(evidence_id),
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS market.security_lifecycle_events (
        event_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        event_type TEXT NOT NULL REFERENCES market.security_event_types(code),
        event_date DATE NOT NULL,
        announced_date DATE,
        record_date DATE,
        symbol TEXT,
        title TEXT NOT NULL,
        description TEXT,
        ratio TEXT,
        consideration TEXT,
        status TEXT NOT NULL DEFAULT 'OBSERVED' CHECK (status IN (
            'ANNOUNCED', 'APPROVED', 'EFFECTIVE', 'COMPLETED', 'CANCELLED', 'OBSERVED', 'UNKNOWN'
        )),
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS market.security_event_isins (
        event_id BIGINT NOT NULL REFERENCES market.security_lifecycle_events(event_id) ON DELETE CASCADE,
        isin TEXT NOT NULL REFERENCES market.security_master(isin),
        role TEXT NOT NULL CHECK (role IN (
            'SUBJECT', 'PREDECESSOR', 'SUCCESSOR', 'ACQUIRER', 'TARGET', 'PARTY', 'OTHER'
        )),
        PRIMARY KEY (event_id, isin, role)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS market.security_event_evidence (
        event_id BIGINT NOT NULL REFERENCES market.security_lifecycle_events(event_id) ON DELETE CASCADE,
        evidence_id BIGINT NOT NULL REFERENCES market.evidence_documents(evidence_id),
        is_primary BOOLEAN NOT NULL DEFAULT FALSE,
        PRIMARY KEY (event_id, evidence_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS market.security_symbol_history (
        mapping_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        isin TEXT NOT NULL REFERENCES market.security_master(isin),
        symbol TEXT NOT NULL,
        series TEXT,
        exchange TEXT CHECK (exchange IN ('NSE', 'BSE', 'OTHER')),
        valid_from DATE NOT NULL,
        valid_to DATE,
        change_type TEXT NOT NULL DEFAULT 'OBSERVED' REFERENCES market.security_event_types(code),
        event_id BIGINT REFERENCES market.security_lifecycle_events(event_id),
        evidence_id BIGINT REFERENCES market.evidence_documents(evidence_id),
        notes TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT security_symbol_history_valid_range CHECK (valid_to IS NULL OR valid_to >= valid_from),
        CONSTRAINT security_symbol_history_obs_uq UNIQUE (isin, symbol, series, valid_from)
    )
    """,
    # indexes (partitioned indexes propagate to every yearly partition)
    "CREATE INDEX IF NOT EXISTS idx_source_file_catalog_dataset_status ON market.source_file_catalog (dataset, status)",
    "CREATE INDEX IF NOT EXISTS idx_source_file_catalog_max_date ON market.source_file_catalog (dataset, max_trade_date)",
    "CREATE INDEX IF NOT EXISTS idx_equity_bhavcopy_raw_symbol_date ON market.equity_bhavcopy_raw (symbol, trade_date)",
    "CREATE INDEX IF NOT EXISTS idx_equity_bhavcopy_raw_source_file ON market.equity_bhavcopy_raw (source_file_id)",
    "CREATE INDEX IF NOT EXISTS idx_equity_bhavcopy_adjusted_symbol_date ON market.equity_bhavcopy_adjusted (symbol, trade_date)",
    "CREATE INDEX IF NOT EXISTS idx_equity_bhavcopy_adjusted_source_file ON market.equity_bhavcopy_adjusted (source_file_id)",
    "CREATE INDEX IF NOT EXISTS idx_fno_bhavcopy_raw_trade_date_brin ON market.fno_bhavcopy_raw USING BRIN (trade_date) WITH (pages_per_range = 32)",
    "CREATE INDEX IF NOT EXISTS idx_fno_bhavcopy_raw_symbol_date ON market.fno_bhavcopy_raw (symbol, trade_date)",
    "CREATE INDEX IF NOT EXISTS idx_fno_bhavcopy_raw_expiry ON market.fno_bhavcopy_raw (symbol, expiry_date, option_type, strike_price)",
    "CREATE INDEX IF NOT EXISTS idx_fno_bhavcopy_raw_source_file ON market.fno_bhavcopy_raw (source_file_id)",
    "CREATE INDEX IF NOT EXISTS idx_equity_bhavcopy_raw_isin_date ON market.equity_bhavcopy_raw (isin, trade_date) WHERE isin IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_equity_bhavcopy_adjusted_isin_date ON market.equity_bhavcopy_adjusted (isin, trade_date) WHERE isin IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_fno_bhavcopy_raw_isin_date ON market.fno_bhavcopy_raw (isin, trade_date) WHERE isin IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_evidence_documents_authority_date ON market.evidence_documents (source_authority, document_date)",
    "CREATE INDEX IF NOT EXISTS idx_evidence_documents_sha256 ON market.evidence_documents (sha256)",
    "CREATE INDEX IF NOT EXISTS idx_security_master_symbol ON market.security_master (current_symbol)",
    "CREATE INDEX IF NOT EXISTS idx_security_master_status ON market.security_master (status)",
    "CREATE INDEX IF NOT EXISTS idx_security_master_evidence ON market.security_master (evidence_id)",
    "CREATE INDEX IF NOT EXISTS idx_security_lifecycle_events_date ON market.security_lifecycle_events (event_date)",
    "CREATE INDEX IF NOT EXISTS idx_security_lifecycle_events_type ON market.security_lifecycle_events (event_type)",
    "CREATE INDEX IF NOT EXISTS idx_security_lifecycle_events_symbol ON market.security_lifecycle_events (symbol)",
    "CREATE INDEX IF NOT EXISTS idx_security_symbol_history_isin_range ON market.security_symbol_history (isin, valid_from, valid_to)",
    "CREATE INDEX IF NOT EXISTS idx_security_symbol_history_symbol_range ON market.security_symbol_history (symbol, valid_from, valid_to)",
    "CREATE INDEX IF NOT EXISTS idx_security_symbol_history_evidence ON market.security_symbol_history (evidence_id)",
    # table comments
    "COMMENT ON TABLE market.schema_meta IS 'Market bhavcopy PostgreSQL schema version and metadata'",
    "COMMENT ON TABLE market.migration_runs IS 'Migration/load batch log for raw and adjusted bhavcopy stores'",
    "COMMENT ON TABLE market.source_file_catalog IS 'Lineage catalog: one row per source CSV/Parquet file; drives idempotent reload and verification'",
    "COMMENT ON TABLE market.equity_bhavcopy_raw IS 'Canonical raw NSE equity bhavcopy (legacy + modern schemas normalised); partitioned by trade_date year'",
    "COMMENT ON TABLE market.equity_bhavcopy_adjusted IS 'Canonical split/bonus-adjusted NSE equity bhavcopy; partitioned by trade_date year'",
    "COMMENT ON TABLE market.fno_bhavcopy_raw IS 'Canonical raw NSE F&O bhavcopy (legacy + modern schemas normalised); partitioned by trade_date year'",
    "COMMENT ON TABLE market.evidence_documents IS 'Evidence registry: NSE/BSE/SEBI/MCA/company source documents (URL, local file, sha256, capture date)'",
    "COMMENT ON TABLE market.security_master IS 'One row per ISIN: instrument identity, current symbol/series, lifecycle status and primary evidence'",
    "COMMENT ON TABLE market.security_symbol_history IS 'Time-bounded ISIN -> symbol/series mappings, including symbol/series/ISIN changes with evidence'",
    "COMMENT ON TABLE market.security_lifecycle_events IS 'Security lifecycle events: listing, delisting, merger, demerger, takeover, scheme, ISIN change, etc.'",
    "COMMENT ON TABLE market.security_event_isins IS 'Links lifecycle events to one or more ISINs with role (subject/predecessor/successor/acquirer/target)'",
    "COMMENT ON TABLE market.security_event_evidence IS 'Links lifecycle events to one or more evidence documents (primary/auxiliary)'",
)


def ensure_market_schema(con) -> None:
    """Create the market schema and all tables/indexes (idempotent)."""
    for statement in _DDL:
        con.execute(statement)
    for code, label in SECURITY_EVENT_TYPES:
        con.execute(
            "INSERT INTO market.security_event_types (code, label) VALUES (%s, %s) "
            "ON CONFLICT (code) DO UPDATE SET label = EXCLUDED.label",
            (code, label),
        )
    con.execute(
        "INSERT INTO market.schema_meta (key, value, updated_at) VALUES ('schema_version', %s, now()) "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()",
        (SCHEMA_VERSION,),
    )
    con.commit()


def partition_name(table: str, year: int) -> str:
    if table not in PARTITIONED_TABLES:
        raise ValueError(f"unsupported partitioned table: {table!r}")
    return f"{table}_p{int(year)}"


def ensure_year_partition(con, table: str, year: int) -> str:
    """Attach a yearly RANGE partition (idempotent). Must be empty in default partition for that range."""
    name = partition_name(table, year)
    start = f"{int(year):04d}-01-01"
    end = f"{int(year) + 1:04d}-01-01"
    con.execute(
        f'CREATE TABLE IF NOT EXISTS market."{name}" PARTITION OF market."{table}" '
        f"FOR VALUES FROM ('{start}') TO ('{end}')"
    )
    con.commit()
    return name


def describe_schema(con) -> dict[str, Any]:
    """Return a JSON-serialisable snapshot of the market schema."""
    tables = con.execute(
        """
        SELECT c.relname AS table_name,
               c.relkind,
               COALESCE(p.relname, '') AS parent_table
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_inherits i ON i.inhrelid = c.oid
        LEFT JOIN pg_class p ON p.oid = i.inhparent
        WHERE n.nspname = 'market' AND c.relkind IN ('r', 'p')
        ORDER BY c.relname
        """
    ).fetchall()
    columns = con.execute(
        """
        SELECT table_name, ordinal_position, column_name, data_type, is_nullable, column_default
        FROM information_schema.columns
        WHERE table_schema = 'market'
        ORDER BY table_name, ordinal_position
        """
    ).fetchall()
    constraints = con.execute(
        """
        SELECT tc.table_name, tc.constraint_name, tc.constraint_type, kcu.column_name
        FROM information_schema.table_constraints tc
        LEFT JOIN information_schema.key_column_usage kcu
          ON kcu.constraint_name = tc.constraint_name AND kcu.table_schema = tc.table_schema
        WHERE tc.table_schema = 'market'
        ORDER BY tc.table_name, tc.constraint_name, kcu.ordinal_position
        """
    ).fetchall()
    indexes = con.execute(
        "SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'market' ORDER BY tablename, indexname"
    ).fetchall()
    return {
        "tables": [dict(r) for r in tables],
        "columns": [dict(r) for r in columns],
        "constraints": [dict(r) for r in constraints],
        "indexes": [dict(r) for r in indexes],
    }
