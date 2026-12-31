"""Generate one multi-panel indicative chart for the random-10 cash weekly test.

Weekly close price + trade entry/exit markers + RSI(14)/SMA(14 of RSI) pane.
Period displayed ~1 year (Nov 2025 -> Dec 2026), analysis window starts 2025-12-26.
Saves docs/research/random10_weekly_rsi_chart_1y.png.
"""
from __future__ import annotations

import random
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd

from engines.common import config as cfg
from engines.rsi_cross.indicators import Bar, compute_indicators, resample_daily_bars

OUT = Path("docs/research/random10_weekly_rsi_chart_1y.png")
START = "2025-12-26"
END = "2026-12-24"
PLOT_FROM = pd.Timestamp("2025-11-01")
PLOT_TO = pd.Timestamp("2026-12-31")

con = duckdb.connect(str(cfg.RSI_CROSS_DB), read_only=True)
active = [r[0] for r in con.execute("SELECT symbol FROM universe WHERE is_active ORDER BY symbol").fetchall()]
cash = con.execute(
    "SELECT symbol, trade_date, open, high, low, close, volume FROM cash_bars ORDER BY symbol, trade_date"
).fetchdf()
con.close()
picks = sorted(random.Random(20261230).sample(active, 10))
cash["trade_date"] = pd.to_datetime(cash["trade_date"]).dt.date

fig = plt.figure(figsize=(20, 29), facecolor="#0e1117")
fig.suptitle(
    "Random 10 F&O stocks — Weekly RSI(14) vs SMA(14 of RSI) — cash weekly — 2025-12-26 to 2026-12-24\n"
    "Flat-start both-direction reversal at every opposite cross (weekly close), no SL, gross returns before costs",
    fontsize=15, color="#e6edf3", y=0.985,
)
outer = fig.add_gridspec(5, 2, left=0.05, right=0.985, top=0.955, bottom=0.035, hspace=0.55, wspace=0.14)
legend_handles = []
summary_rows = []

for i, sym in enumerate(picks):
    g = cash[cash["symbol"] == sym].sort_values("trade_date")
    bars = [Bar(r.trade_date, float(r.open), float(r.high), float(r.low), float(r.close), float(r.volume or 0))
            for r in g.itertuples()]
    w = resample_daily_bars(bars, "1W")
    ind = compute_indicators(w, 14, 14)
    dates = [pd.Timestamp(b.date) for b in ind]
    closes = [b.close for b in ind]
    rsis = [b.rsi for b in ind]
    mas = [b.rsi_ma for b in ind]

    trades = []
    pos = None
    for b in ind:
        sig = "UP" if b.cross_up else ("DN" if b.cross_dn else None)
        if sig is None:
            continue
        if pos is None:
            if START <= str(b.date) <= END:
                pos = {"dir": "LONG" if sig == "UP" else "SHORT", "entry_date": str(b.date), "entry": b.close}
        else:
            opp = (pos["dir"] == "LONG" and sig == "DN") or (pos["dir"] == "SHORT" and sig == "UP")
            if opp:
                ret = ((b.close - pos["entry"]) / pos["entry"] * 100) * (1 if pos["dir"] == "LONG" else -1)
                trades.append({
                    "symbol": sym, "direction": pos["dir"],
                    "entry_date": pos["entry_date"], "exit_date": str(b.date),
                    "entry": pos["entry"], "exit": b.close, "gross_return_pct": ret,
                })
                if START <= str(b.date) <= END:
                    pos = {"dir": "SHORT" if pos["dir"] == "LONG" else "LONG",
                           "entry_date": str(b.date), "entry": b.close}
                else:
                    pos = None
    n = len(trades)
    wins = sum(1 for t in trades if t["gross_return_pct"] > 0)
    tot = sum(t["gross_return_pct"] for t in trades)
    open_text = f" | OPEN {pos['dir']} since {pos['entry_date']}" if pos else ""
    summary_rows.append((sym, n, wins, tot, pos["dir"] if pos else ""))

    inner = outer[i // 2, i % 2].subgridspec(2, 1, height_ratios=[3.0, 1.25], hspace=0.06)
    ax = fig.add_subplot(inner[0])
    axr = fig.add_subplot(inner[1], sharex=ax)
    for a in (ax, axr):
        a.set_facecolor("#111826")
        a.tick_params(colors="#9aa4b2", labelsize=8)
        for sp in a.spines.values():
            sp.set_color("#2a3446")
        a.grid(True, color="#1f2a3a", linewidth=0.6)

    ax.plot(dates, closes, color="#58a6ff", linewidth=1.7, label="Weekly close")
    # Trade entry/exit markers + connecting dashed line
    for t in trades:
        ed, xd = pd.Timestamp(t["entry_date"]), pd.Timestamp(t["exit_date"])
        col = "#22c55e" if t["direction"] == "LONG" else "#ef4444"
        ax.plot([ed, xd], [t["entry"], t["exit"]], color=col, linewidth=0.9, alpha=0.45, linestyle="--")
        marker = "^" if t["direction"] == "LONG" else "v"
        ax.scatter([ed], [t["entry"]], marker=marker, s=60, color=col, edgecolor="white", linewidth=0.5, zorder=5)
        ax.scatter([xd], [t["exit"]], marker="x", s=38, color="#cbd5e1", linewidth=1.1, zorder=6)
    if pos:
        ed = pd.Timestamp(pos["entry_date"])
        col = "#22c55e" if pos["dir"] == "LONG" else "#ef4444"
        marker = "^" if pos["dir"] == "LONG" else "v"
        ax.scatter([ed], [pos["entry"]], marker=marker, s=85, color=col, edgecolor="white", linewidth=0.8, zorder=7)

    ax.set_xlim(PLOT_FROM, PLOT_TO)
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b '%y"))
    ax.set_ylabel("Price (Rs)", color="#9aa4b2", fontsize=8)
    ax.set_title(
        f"{sym}   |   closed={n}  wins={wins}  sum gross={tot:+.2f}%{open_text}",
        color="#e6edf3", fontsize=11, loc="left", pad=6, fontweight="bold",
    )

    axr.plot(dates, rsis, color="#b39ddb", linewidth=1.1, label="RSI(14)")
    axr.plot(dates, mas, color="#e6c84f", linewidth=1.1, label="SMA(14 of RSI)")
    axr.axhline(70, color="#4b5563", linewidth=0.6, linestyle=":")
    axr.axhline(30, color="#4b5563", linewidth=0.6, linestyle=":")
    axr.set_ylim(0, 100)
    axr.set_xlim(PLOT_FROM, PLOT_TO)
    axr.set_ylabel("RSI", color="#9aa4b2", fontsize=8)
    axr.set_xlabel("Week (2025-12-26 to 2026-12-24 analysis window)", color="#6b7280", fontsize=7.5)
    axr.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    axr.xaxis.set_major_formatter(mdates.DateFormatter("%b '%y"))
    # mark cross events (tiny)
    for b, d in zip(ind, dates):
        if PLOT_FROM <= d <= PLOT_TO and (b.cross_up or b.cross_dn):
            col = "#22c55e" if b.cross_up else "#ef4444"
            axr.scatter([d], [b.rsi], s=14, color=col, zorder=5)

# figure-level legend
from matplotlib.lines import Line2D
legend_handles = [
    Line2D([0], [0], color="#58a6ff", lw=1.8, label="Weekly close price"),
    Line2D([0], [0], color="#b39ddb", lw=1.2, label="RSI(14)"),
    Line2D([0], [0], color="#e6c84f", lw=1.2, label="SMA(14 of RSI)"),
    Line2D([0], [0], marker="^", color="w", markerfacecolor="#22c55e", markersize=9, label="LONG entry (cross-up)"),
    Line2D([0], [0], marker="v", color="w", markerfacecolor="#ef4444", markersize=9, label="SHORT entry (cross-down)"),
    Line2D([0], [0], marker="x", color="#cbd5e1", markerfacecolor="#cbd5e1", linestyle="None", markersize=8, label="Exit (opposite cross close)"),
]
fig.legend(handles=legend_handles, loc="lower center", ncol=6, frameon=False, labelcolor="#c9d1d9", fontsize=9, bbox_to_anchor=(0.5, 0.006))
OUT.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT, dpi=110, facecolor=fig.get_facecolor())
plt.close(fig)
print("saved", OUT, "bytes", OUT.stat().st_size)
for row in summary_rows:
    print(row)
