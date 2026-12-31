"""Chart for the randomly picked stock (BRITANNIA) from the adapted 5m ORB replay."""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from matplotlib.patches import Rectangle

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "research" / "intraday_orb_5m_BRITANNIA_20261230.png"
UP = "#12805c"
DOWN = "#c0392b"
VWAP_C = "#e67e22"


def load(sym: str) -> pd.DataFrame:
    df = pd.read_parquet(ROOT / "data" / "intraday" / "futures_real" / sym / "5m.parquet",
                         columns=["timestamp", "open", "high", "low", "close", "volume", "oi"])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df.sort_values("timestamp").reset_index(drop=True)


def main() -> int:
    df = load("BRITANNIA")
    day = df[df["timestamp"].dt.strftime("%Y-%m-%d") == "2026-12-03"].reset_index(drop=True)
    day["minute"] = day.timestamp.dt.hour * 60 + day.timestamp.dt.minute
    day = day[day["minute"] < 15 * 60 + 30].reset_index(drop=True)
    day["tp"] = (day["high"] + day["low"] + day["close"]) / 3
    day["vwap"] = (day["tp"] * day["volume"]).cumsum() / day["volume"].cumsum()

    entry, stop, target, exit_px = 4857.0, 4875.633208, 4819.733584, 4875.633208
    or_hi, or_lo = 4920.0, 4864.5
    entry_time = pd.Timestamp("2026-12-03 09:50:00")
    exit_time = pd.Timestamp("2026-12-03 14:40:00")

    fig = plt.figure(figsize=(16.5, 10.5), facecolor="white")
    gs = fig.add_gridspec(2, 2, height_ratios=[2.7, 1.15], width_ratios=[1.65, 1.0],
                          hspace=0.42, wspace=0.16, left=0.06, right=0.975, top=0.91, bottom=0.08)

    # main intraday chart
    ax = fig.add_subplot(gs[0, :])
    xs = np.arange(len(day))
    for i, row in day.iterrows():
        o, h, l, c = row["open"], row["high"], row["low"], row["close"]
        col = UP if c >= o else DOWN
        ax.vlines(i, l, h, color=col, linewidth=1.0, zorder=2)
        lo, hi = sorted((o, c))
        height = max(hi - lo, 0.8)
        ax.add_patch(Rectangle((i - 0.32, lo), 0.64, height, facecolor=col if c < o else "white",
                               edgecolor=col, linewidth=1.0, zorder=3))
    ax.plot(xs, day["vwap"], color=VWAP_C, linewidth=1.8, label="VWAP", zorder=5)
    ax.axhline(or_hi, color="#8e44ad", linestyle=":", linewidth=1.3, label=f"Opening range high {or_hi:,.2f}")
    ax.axhline(or_lo, color="#8e44ad", linestyle=":", linewidth=1.1, alpha=0.85, label=f"Opening range low {or_lo:,.2f}")
    ax.axhline(entry, color="#1f618d", linestyle="-", linewidth=1.1, alpha=0.9, label=f"Short entry {entry:,.2f}")
    ax.axhline(stop, color=DOWN, linestyle="--", linewidth=1.3, label=f"Stop = VWAP {stop:,.2f}")
    ax.axhline(target, color=UP, linestyle="--", linewidth=1.3, label=f"Target = 2R {target:,.2f}")

    ei = int(day.index[day.timestamp == entry_time][0])
    xi = int(day.index[day.timestamp == exit_time][0])
    ax.scatter([ei], [entry], marker="v", s=130, color="#1f618d", zorder=7, edgecolor="white", linewidth=1.0)
    ax.annotate("SHORT entry\n09:50 @ 4,857.00", xy=(ei, entry), xytext=(ei - 1.0, 4905),
                fontsize=8.2, color="#1f618d", fontweight="bold", ha="left",
                arrowprops=dict(arrowstyle="->", color="#1f618d", lw=1.1))
    ax.scatter([xi], [exit_px], marker="X", s=170, color=DOWN, zorder=8, edgecolor="white", linewidth=1.0)
    ax.annotate("STOP exit\n14:40 @ 4,875.63", xy=(xi, exit_px), xytext=(xi - 19, 4807),
                fontsize=8.2, color=DOWN, fontweight="bold", ha="left",
                arrowprops=dict(arrowstyle="->", color=DOWN, lw=1.1))
    # shade range
    ax.axhspan(or_lo, or_hi, color="#8e44ad", alpha=0.05, zorder=0)

    tick_pos = [i for i, t in enumerate(day.timestamp) if t.strftime("%H:%M") in ("09:15", "09:45", "10:15", "11:00", "12:00", "13:00", "14:00", "14:40", "15:25")]
    ax.set_xticks(tick_pos)
    ax.set_xticklabels([day.timestamp[i].strftime("%H:%M") for i in tick_pos], fontsize=8.5)
    ax.set_xlim(-1, len(day) + 0.5)
    ax.set_ylim(4800, 4935)
    ax.set_ylabel("Futures price (Rs)", fontsize=9)
    ax.grid(True, color="#e5e7eb", linewidth=0.6, alpha=0.9)
    ax.set_axisbelow(True)
    ax.set_title("BRITANNIA (Dec-2026 futures)  |  3 Dec 2026 5-minute bars  |  short breakdown below 30-min range and VWAP",
                 fontsize=11.5, loc="left", fontweight="bold", color="#111827", pad=10)
    ax.legend(loc="upper right", fontsize=8.2, frameon=True, facecolor="white", framealpha=0.95, ncol=2)

    box = ("TRADE (random pick, seed 20261230)\n"
           "Side: SHORT   Lot: 125\n"
           "Entry: 4,857.00 at 09:50\n"
           "Stop: 4,875.63 (VWAP)\n"
           "Target: 4,819.73 (2R)\n"
           "Exit: 4,875.63 at 14:40 (STOP)\n"
           "Gross: -Rs 2,329.15\n"
           "Net: -Rs 2,963.07 (incl. costs)")
    ax.text(0.985, 0.035, box, transform=ax.transAxes, fontsize=8.4, family="monospace",
            va="bottom", ha="right", bbox=dict(boxstyle="round,pad=0.55", facecolor="#f8fafc", edgecolor="#94a3b8", linewidth=1.0))

    # bottom-left: daily close over 24 sessions
    ax2 = fig.add_subplot(gs[1, 0])
    daily = df.groupby(df["timestamp"].dt.normalize()).agg(close=("close", "last"), high=("high", "max"), low=("low", "min")).reset_index()
    ax2.plot(daily["timestamp"], daily["close"], color="#1f2937", linewidth=1.6)
    trade_day = pd.Timestamp("2026-12-03")
    row_td = daily[daily["timestamp"] == trade_day]
    if len(row_td):
        ax2.scatter(row_td["timestamp"], row_td["close"], color=DOWN, s=45, zorder=5)
        ax2.annotate("trade day\n3 Dec", xy=(trade_day, float(row_td["close"].iloc[0])),
                     xytext=(trade_day - pd.Timedelta(days=5), float(row_td["close"].iloc[0]) - 70),
                     fontsize=8, color=DOWN, arrowprops=dict(arrowstyle="->", color=DOWN, lw=1.0))
    ax2.set_title("BRITANNIA Dec futures - daily close across the 24-session replay", fontsize=9.5, loc="left", fontweight="bold")
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax2.tick_params(axis="both", labelsize=8)
    ax2.grid(True, color="#e5e7eb", linewidth=0.6)
    ax2.set_ylabel("Price (Rs)", fontsize=8.5)

    # bottom-right: summary card
    ax3 = fig.add_subplot(gs[1, 1])
    ax3.axis("off")
    summary = (
        "Adapted 5-min ORB replay (real NFO futures)\n"
        "Universe: 218 F&O symbols  |  24 sessions\n"
        "Period: 25 Nov - 29 Dec 2026\n"
        "------------------------------------------------\n"
        "All trades: 48   |   Win rate: 31.25%\n"
        "Net P&L: -Rs 34,920.08   |   Gross: -Rs 6,443.35\n"
        "Net/trade: -Rs 727.50   |   PF: 0.54\n"
        "Max drawdown: -Rs 41,126.88\n"
        "p vs random: 0.827   ->  FAIL\n"
        "------------------------------------------------\n"
        "BRITANNIA: 1 trade, 0 wins, net -Rs 2,963.07\n"
        "Note: 5m bars adapted (script expects 1m);\n"
        "dev/holdout split = 16/8 sessions, not 3 months.\n"
        "Research backtest only - not a trade recommendation."
    )
    ax3.text(0.0, 0.98, summary, transform=ax3.transAxes, fontsize=8.9, family="monospace",
             va="top", ha="left", linespacing=1.45,
             bbox=dict(boxstyle="round,pad=0.6", facecolor="#f8fafc", edgecolor="#94a3b8", linewidth=1.0))

    fig.savefig(OUT, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("saved", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
