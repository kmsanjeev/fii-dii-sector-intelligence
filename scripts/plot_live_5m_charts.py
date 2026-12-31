"""Render active 5-minute intraday charts for the 2026-12-30 live screen shortlist."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from matplotlib.patches import Rectangle

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "execution"
OUT = ROOT / "docs" / "research"
SUMMARY = json.loads((DATA / "intraday_5m_summary_20261230.json").read_text(encoding="utf-8"))
STOCKS = SUMMARY["stocks"]
NIFTY = SUMMARY["nifty"]

UP = "#12805c"
DOWN = "#c0392b"
VWAP_C = "#e67e22"
EMA_C = "#2471a3"
PREV_C = "#7f8c8d"


def load_bars(sym: str) -> pd.DataFrame:
    fname = f"intraday_5m_{'NSEI' if sym == 'NIFTY 50' else sym}_20261230.csv"
    df = pd.read_csv(DATA / fname)
    dt_col = "Datetime" if "Datetime" in df.columns else df.columns[0]
    df[dt_col] = pd.to_datetime(df[dt_col], utc=True).dt.tz_convert("Asia/Kolkata")
    df = df.set_index(dt_col).sort_index()
    return df[["Open", "High", "Low", "Close", "Volume"]].astype(float)


def calc_lines(df: pd.DataFrame, is_index: bool = False) -> pd.DataFrame:
    df = df.copy()
    if not is_index and df["Volume"].sum() > 0:
        tp = (df["High"] + df["Low"] + df["Close"]) / 3
        df["vwap"] = (tp * df["Volume"]).cumsum() / df["Volume"].cumsum().replace(0, np.nan)
    else:
        df["vwap"] = np.nan
    df["ema20"] = df["Close"].ewm(span=20, adjust=False).mean()
    return df


def draw_panel(ax, axv, sym: str, m: dict, df: pd.DataFrame, is_index: bool = False, compact: bool = False) -> None:
    df = calc_lines(df, is_index)
    xs = np.arange(len(df))
    # candles
    for i, (_, row) in enumerate(df.iterrows()):
        o, h, l, c = row["Open"], row["High"], row["Low"], row["Close"]
        color = UP if c >= o else DOWN
        ax.vlines(i, l, h, color=color, linewidth=0.9, zorder=2)
        body_lo, body_hi = sorted((o, c))
        height = max(body_hi - body_lo, (df["High"].max() - df["Low"].min()) * 0.002)
        ax.add_patch(Rectangle((i - 0.32, body_lo), 0.64, height, facecolor=color if c < o else "white",
                               edgecolor=color, linewidth=0.9, zorder=3))
    # lines
    vwap = df["vwap"]
    if vwap.notna().any():
        ax.plot(xs, vwap, color=VWAP_C, linewidth=1.5, label="VWAP", zorder=4)
    ax.plot(xs, df["ema20"], color=EMA_C, linewidth=1.3, label="20 EMA (5m)", zorder=4)
    prev = m["prev_close"]
    ax.axhline(prev, color=PREV_C, linestyle="--", linewidth=1.0, alpha=0.8, zorder=1)
    # opening range (first 3 bars = 15m)
    orh, orl = float(df["High"].iloc[:3].max()), float(df["Low"].iloc[:3].min())
    ax.axhline(orh, color="#9b59b6", linestyle=":", linewidth=0.9, alpha=0.7)
    ax.axhline(orl, color="#9b59b6", linestyle=":", linewidth=0.9, alpha=0.7)
    # 20D SMA context line if within 6% of price range
    sma20d = m.get("sma20d")
    lo_vis = min(df["Low"].min(), prev) * 0.985
    hi_vis = max(df["High"].max(), prev) * 1.015
    if sma20d and lo_vis <= sma20d <= hi_vis:
        ax.axhline(sma20d, color="#8e44ad", linestyle="-.", linewidth=1.0, alpha=0.8)
        ax.text(len(df) - 0.5, sma20d, f" 20D SMA {sma20d:.2f}", color="#8e44ad", fontsize=7, va="center")

    # last price annotation
    ltp = m["ltp"]
    ax.scatter([len(df) - 1], [ltp], color="#111111", s=16, zorder=6)
    ax.set_xlim(-1, len(df) + 8)
    y_margin = (hi_vis - lo_vis) * 0.06
    ax.set_ylim(lo_vis - y_margin, hi_vis + y_margin)
    ax.grid(True, color="#e5e7eb", linewidth=0.5, alpha=0.8)
    ax.set_axisbelow(True)

    # ticks
    tick_pos = [i for i, t in enumerate(df.index) if t.strftime("%H:%M") in ("09:15", "10:00", "11:00", "12:00", "12:45", "13:00", "14:00", "15:00", "15:25")]
    ax.set_xticks(tick_pos)
    ax.set_xticklabels([df.index[i].strftime("%H:%M") for i in tick_pos], fontsize=7.5)
    ax.tick_params(axis="y", labelsize=7.5)
    if not compact:
        ax.set_ylabel("Price (Rs)", fontsize=8)

    # volume subplot
    colors = [UP if c >= o else DOWN for o, c in zip(df["Open"], df["Close"])]
    if is_index or df["Volume"].sum() == 0:
        axv.plot(xs, np.zeros(len(df)), color="#cccccc", linewidth=0.5)
        axv.text(0.5, 0.5, "Index - volume not shown", transform=axv.transAxes, ha="center", va="center", fontsize=7, color="#888888")
    else:
        axv.bar(xs, df["Volume"], color=colors, width=0.7, alpha=0.55)
    axv.set_xlim(-1, len(df) + 8)
    axv.set_xticks(tick_pos)
    axv.set_xticklabels([])
    axv.tick_params(axis="y", labelsize=6.5)
    axv.grid(True, axis="y", color="#e5e7eb", linewidth=0.5, alpha=0.8)
    axv.set_ylabel("Vol", fontsize=7)

    # title
    status = "ABOVE VWAP+20EMA" if (m["above_vwap"] and m["above_ema20"]) else (
        "ABOVE VWAP" if m["above_vwap"] else ("ABOVE 20EMA only" if m["above_ema20"] else "BELOW VWAP+20EMA"))
    if is_index:
        title = (f"NIFTY 50   {m['ltp']:,.2f}   ({m['chg_pct']:+.2f}%)\n"
                 f"day low {m['day_low']:,.2f}  |  {'above' if m['ltp'] > m['ema20'] else 'below'} 20EMA {m['ema20']:,.2f}")
    else:
        title = (f"{sym}   Rs {ltp:,.2f}   ({m['chg_pct']:+.2f}%)   |   {status}\n"
                 f"VWAP {m['vwap']:,.2f}   20EMA {m['ema20']:,.2f}   |   RS {int(round(m['rs_rank'] * 100))}th   score {m['long_score']}")
    ax.set_title(title, fontsize=8.6 if not compact else 8.0, loc="left", fontweight="bold", color="#111827", pad=5)
    # legend small
    ax.legend(loc="upper left", fontsize=7, frameon=False, ncol=2)


def render(symbols: list[str], out_path: Path, ncols: int = 2, figsize=(18, 12.5), include_index: bool = False) -> None:
    panels = list(symbols)
    if include_index:
        panels = ["NIFTY 50"] + panels
    n = len(panels)
    nrows = int(np.ceil(n / ncols))
    fig = plt.figure(figsize=figsize, facecolor="white")
    outer = fig.add_gridspec(nrows * 2, ncols, height_ratios=[3.2, 1] * nrows, hspace=0.55, wspace=0.16)
    for k, sym in enumerate(panels):
        r, c = divmod(k, ncols)
        ax = fig.add_subplot(outer[r * 2, c])
        axv = fig.add_subplot(outer[r * 2 + 1, c], sharex=ax)
        if sym == "NIFTY 50":
            m = NIFTY
            df = load_bars("NIFTY 50")
            draw_panel(ax, axv, sym, m, df, is_index=True)
        else:
            m = STOCKS[sym]
            df = load_bars(sym)
            draw_panel(ax, axv, sym, m, df)
    fig.suptitle("Live 5-minute charts | NSE 30 Dec 2026, through 12:45 IST | snapshot may be delayed",
                 fontsize=13, fontweight="bold", y=0.995, color="#111827")
    fig.text(0.5, 0.002, "Green/red candles; orange = session VWAP; blue = 20 EMA (5m); grey dashed = previous close; "
             "purple dotted = 15m opening range; purple dash-dot = 20D SMA when in range. Research screen only, not a trade recommendation.",
             ha="center", fontsize=8, color="#4b5563")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("saved", out_path)


def main() -> int:
    primary = ["INDHOTEL", "360ONE", "MOTILALOFS", "ACUTAAS", "NYKAA", "ZYDUSLIFE"]
    secondary = ["KALYANKJIL", "ANANDRATHI", "PHOENIXLTD", "KOTAKBANK"]
    render(primary, OUT / "live_5m_primary_20261230.png", ncols=2, figsize=(18, 13.5))
    render(secondary, OUT / "live_5m_secondary_20261230.png", ncols=2, figsize=(18, 9.5), include_index=True)
    # Individual charts
    for sym in primary + secondary:
        render([sym], OUT / f"live_5m_{sym}_20261230.png", ncols=1, figsize=(11, 5.6))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
