"""Native RSI Cross research module (Phase 1).

Ports the standalone RSI Cross engine onto platform data:
  - continuous stock futures from platform F&O bhavcopy (legacy + UDiFF)
  - cash history from platform stock_history cache
  - RSI(14) + SMA(14) of RSI (TradingView-style Wilder RSI)
  - derived DuckDB store under ``data/rsi_cross/``
  - read-only NSE MCP live layer (live cash quotes/snapshot)
"""

from __future__ import annotations

__all__ = ["__version__"]

__version__ = "1.0.0"
