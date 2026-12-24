"""Pure RSI/MA indicators and chart helpers for the RSI Cross module.

Copied from the verified standalone ``rsi-cross`` engine
(``screener_app/screener/services/market_data.py``): TradingView-style
SMA-seeded Wilder RSI(14), SMA(14) of RSI, cross detection, weekly resampling,
screener row construction and SVG chart payload/render helpers.

No file or network I/O in this module; callers pass ``Bar`` sequences.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from html import escape as html_escape
from typing import Any


class MarketDataError(RuntimeError):
    """Raised when market data cannot be loaded or is invalid."""


@dataclass(slots=True)
class Bar:
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: float
    oi: float = 0.0
    roll: bool = False
    contract_expiry: str = ""


@dataclass(slots=True)
class IndicatorBar:
    date: date
    close: float
    rsi: float | None
    rsi_ma: float | None
    cross_up: bool
    cross_dn: bool
    open: float = 0.0
    high: float = 0.0
    low: float = 0.0
    volume: float = 0.0
    oi: float = 0.0
    roll: bool = False
    contract_expiry: str = ""


@dataclass
class SymbolRecord:
    symbol: str
    slug: str
    universe: str
    bars_by_tf: dict[str, list[Bar]]
    _indicator_cache: dict[str, list[IndicatorBar]] = field(default_factory=dict)

    def indicator_bars(self, timeframe: str) -> list[IndicatorBar]:
        tf = normalize_timeframe(timeframe)
        if tf not in self._indicator_cache:
            self._indicator_cache[tf] = compute_indicators(self.bars_by_tf.get(tf, []))
        return self._indicator_cache[tf]


def normalize_timeframe(value: str | None) -> str:
    return "1W" if str(value or "").strip().upper() == "1W" else "1D"


def parse_date(raw: Any) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    text = str(raw).strip()
    if not text or text.lower() in {"nan", "nat", "none"}:
        return None
    candidate = text[:10]
    try:
        return date.fromisoformat(candidate)
    except ValueError:
        pass
    for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%Y", "%d-%b-%y"):
        try:
            return datetime.strptime(text[:11].strip(), fmt).date()
        except ValueError:
            continue
    return None


# Backwards-compatible private alias used by ported NSE MCP helpers.
_parse_date = parse_date


def to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    text = str(value).strip().replace(",", "")
    if not text or text.lower() in {"nan", "none", "-"}:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


_float = to_float


def _rsi_value(avg_gain: float, avg_loss: float) -> float:
    if avg_gain == 0 and avg_loss == 0:
        return 50.0
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def compute_rsi_tv(closes: list[float], length: int = 14) -> list[float | None]:
    """Wilder RSI seeded with the SMA of the first ``length`` changes (TradingView style)."""
    n = len(closes)
    out: list[float | None] = [None] * n
    if length <= 0 or n <= length:
        return out
    gains = [0.0] * n
    losses = [0.0] * n
    for i in range(1, n):
        change = closes[i] - closes[i - 1]
        if change > 0:
            gains[i] = change
        elif change < 0:
            losses[i] = -change
    avg_gain = sum(gains[1 : length + 1]) / length
    avg_loss = sum(losses[1 : length + 1]) / length
    out[length] = _rsi_value(avg_gain, avg_loss)
    for i in range(length + 1, n):
        avg_gain = (avg_gain * (length - 1) + gains[i]) / length
        avg_loss = (avg_loss * (length - 1) + losses[i]) / length
        out[i] = _rsi_value(avg_gain, avg_loss)
    return out


def compute_sma(values: list[float | None], length: int) -> list[float | None]:
    n = len(values)
    out: list[float | None] = [None] * n
    if length <= 0:
        return out
    window: deque[float | None] = deque()
    total = 0.0
    valid = 0
    for i, value in enumerate(values):
        window.append(value)
        if value is not None:
            total += value
            valid += 1
        if len(window) > length:
            old = window.popleft()
            if old is not None:
                total -= old
                valid -= 1
        if i >= length - 1 and valid == length:
            out[i] = total / length
    return out


def compute_indicators(bars: list[Bar], rsi_len: int = 14, ma_len: int = 14) -> list[IndicatorBar]:
    if not bars:
        return []
    closes = [b.close for b in bars]
    rsi = compute_rsi_tv(closes, rsi_len)
    ma = compute_sma(rsi, ma_len)
    result: list[IndicatorBar] = []
    prev_valid = False
    prev_above = False
    for bar, r, m in zip(bars, rsi, ma):
        valid = r is not None and m is not None
        above = bool(valid and r > m)
        below = bool(valid and r < m)
        cross_up = bool(valid and prev_valid and above and not prev_above)
        cross_dn = bool(valid and prev_valid and below and prev_above)
        result.append(
            IndicatorBar(
                bar.date, bar.close, r, m, cross_up, cross_dn,
                bar.open, bar.high, bar.low, bar.volume,
                bar.oi, bar.roll, bar.contract_expiry,
            )
        )
        prev_valid = valid
        prev_above = above
    return result


def last_cross_info(series: list[IndicatorBar]) -> tuple[str, int | None]:
    """Return the most recent cross direction ("up"/"down") and how many bars ago it was."""
    for offset, bar in enumerate(reversed(series)):
        if bar.cross_up:
            return "up", offset
        if bar.cross_dn:
            return "down", offset
    return "", None


def resample_weekly(daily: list[Bar]) -> list[Bar]:
    """Resample daily bars to ISO-week bars labelled with each period's last trading date."""
    if not daily:
        return []
    groups: list[list[Bar]] = []
    last_key: tuple[int, int] | None = None
    for bar in daily:
        iso = bar.date.isocalendar()
        key = (int(iso[0]), int(iso[1]))
        if key != last_key:
            groups.append([bar])
            last_key = key
        else:
            groups[-1].append(bar)
    weekly: list[Bar] = []
    for group in groups:
        weekly.append(
            Bar(
                date=group[-1].date,
                open=group[0].open,
                high=max(b.high for b in group),
                low=min(b.low for b in group),
                close=group[-1].close,
                volume=sum(b.volume for b in group),
                oi=group[-1].oi,
                roll=any(b.roll for b in group),
                contract_expiry=group[-1].contract_expiry,
            )
        )
    return weekly


def resample_daily_bars(bars: list[Bar], timeframe: str) -> list[Bar]:
    """Aggregate daily cash bars into 1D, ISO-week (1W) or calendar-month (1M) candles."""
    tf = str(timeframe or "1D").strip().upper()
    if tf not in ("1D", "1W", "1M"):
        tf = "1D"
    if tf == "1D":
        return list(bars)
    if not bars:
        return []
    groups: list[list[Bar]] = []
    last_key: tuple[int, int] | None = None
    for bar in bars:
        if tf == "1W":
            iso = bar.date.isocalendar()
            key = (int(iso[0]), int(iso[1]))
        else:
            key = (bar.date.year, bar.date.month)
        if key != last_key:
            groups.append([bar])
            last_key = key
        else:
            groups[-1].append(bar)
    result: list[Bar] = []
    for group in groups:
        result.append(
            Bar(
                date=group[-1].date,
                open=group[0].open,
                high=max(b.high for b in group),
                low=min(b.low for b in group),
                close=group[-1].close,
                volume=sum(b.volume for b in group),
            )
        )
    return result


def _range_52w(series: list[IndicatorBar]) -> tuple[float | None, float | None]:
    window = series[-252:]
    if not window:
        return None, None
    highs = [b.high if b.high > 0 else b.close for b in window]
    lows = [b.low if b.low > 0 else b.close for b in window]
    high, low = max(highs), min(lows)
    if high <= low:
        return None, None
    return high, low


def build_screener_row(
    *,
    symbol: str,
    slug: str,
    timeframe: str,
    series: list[IndicatorBar],
    universe: str = "F&O Stock Futures",
    sector: str = "",
    theme: str = "",
    nifty_regime: str = "Unavailable",
    nifty_close: float | None = None,
    nifty_sma200: float | None = None,
    high_52w: float | None = None,
    low_52w: float | None = None,
    live_used: bool = False,
) -> dict[str, Any]:
    """Build one screener row from an indicator series (shared by futures + cash)."""
    last = series[-1] if series else None
    if last is None:
        return {
            "symbol": symbol,
            "slug": slug,
            "universe": universe,
            "sector": sector,
            "theme": theme,
            "timeframe": timeframe,
            "date": None,
            "close": None,
            "change_1d_pct": None,
            "change_5d_pct": None,
            "volume": None,
            "volume_change_pct": None,
            "rsi": None,
            "rsi_ma": None,
            "rsi_gap": None,
            "rsi_change": None,
            "cross_up": False,
            "cross_dn": False,
            "signal": "No data",
            "signal_key": "none",
            "trend": "Unavailable",
            "trend_key": "",
            "last_cross": "",
            "bars_since_cross": None,
            "oi": None,
            "oi_change_pct": None,
            "oi_roll": False,
            "high_52w": high_52w,
            "low_52w": low_52w,
            "pos_52w": None,
            "nifty_regime": nifty_regime,
            "nifty_close": nifty_close,
            "nifty_sma200": nifty_sma200,
            "bars_count": 0,
            "live_used": bool(live_used),
        }
    change_1d = None
    change_5d = None
    if len(series) >= 2 and series[-2].close:
        change_1d = (last.close / series[-2].close - 1.0) * 100.0
    if len(series) >= 6 and series[-6].close:
        change_5d = (last.close / series[-6].close - 1.0) * 100.0
    volume_change_pct = None
    if len(series) >= 2 and last.volume and series[-2].volume:
        volume_change_pct = (last.volume / series[-2].volume - 1.0) * 100.0
    if last.cross_up:
        signal, signal_key = "Crossed up", "cross_up"
    elif last.cross_dn:
        signal, signal_key = "Crossed down", "cross_dn"
    elif last.rsi is not None and last.rsi_ma is not None and last.rsi > last.rsi_ma:
        signal, signal_key = "Above MA", "above_ma"
    elif last.rsi is not None and last.rsi_ma is not None:
        signal, signal_key = "Below MA", "below_ma"
    else:
        signal, signal_key = "Insufficient history", "none"
    trend_key = "above" if last.rsi is not None and last.rsi_ma is not None and last.rsi > last.rsi_ma else (
        "below" if last.rsi is not None and last.rsi_ma is not None else ""
    )
    trend = "Above" if trend_key == "above" else ("Below" if trend_key == "below" else "Unavailable")
    rsi_gap = (
        round(last.rsi - last.rsi_ma, 2)
        if last.rsi is not None and last.rsi_ma is not None
        else None
    )
    rsi_change = (
        round(last.rsi - series[-2].rsi, 2)
        if len(series) >= 2 and last.rsi is not None and series[-2].rsi is not None
        else None
    )
    last_cross, bars_since_cross = last_cross_info(series)
    oi = round(last.oi, 2) if last.oi else None
    rolled = bool(last.roll) or (
        len(series) >= 2
        and bool(last.contract_expiry)
        and bool(series[-2].contract_expiry)
        and last.contract_expiry != series[-2].contract_expiry
    )
    oi_change_pct = None
    if len(series) >= 2 and last.oi and series[-2].oi and not rolled:
        oi_change_pct = round((last.oi / series[-2].oi - 1.0) * 100.0, 2)

    computed_high, computed_low = _range_52w(series)
    if high_52w is None:
        high_52w = computed_high
    if low_52w is None:
        low_52w = computed_low
    pos_52w = None
    if high_52w is not None and low_52w is not None and high_52w > low_52w:
        pos_52w = max(0.0, min(100.0, (last.close - low_52w) / (high_52w - low_52w) * 100.0))

    return {
        "symbol": symbol,
        "slug": slug,
        "universe": universe,
        "sector": sector,
        "theme": theme,
        "timeframe": timeframe,
        "date": last.date.isoformat(),
        "close": round(last.close, 2),
        "change_1d_pct": round(change_1d, 2) if change_1d is not None else None,
        "change_5d_pct": round(change_5d, 2) if change_5d is not None else None,
        "volume": round(last.volume, 2) if last.volume else 0.0,
        "volume_change_pct": round(volume_change_pct, 2) if volume_change_pct is not None else None,
        "rsi": round(last.rsi, 2) if last.rsi is not None else None,
        "rsi_ma": round(last.rsi_ma, 2) if last.rsi_ma is not None else None,
        "rsi_gap": rsi_gap,
        "rsi_change": rsi_change,
        "cross_up": bool(last.cross_up),
        "cross_dn": bool(last.cross_dn),
        "signal": signal,
        "signal_key": signal_key,
        "trend": trend,
        "trend_key": trend_key,
        "last_cross": last_cross,
        "bars_since_cross": bars_since_cross,
        "oi": oi,
        "oi_change_pct": oi_change_pct,
        "oi_roll": bool(rolled),
        "high_52w": round(high_52w, 2) if high_52w is not None else None,
        "low_52w": round(low_52w, 2) if low_52w is not None else None,
        "pos_52w": round(pos_52w, 1) if pos_52w is not None else None,
        "nifty_regime": nifty_regime,
        "nifty_close": nifty_close,
        "nifty_sma200": nifty_sma200,
        "bars_count": len(series),
        "live_used": bool(live_used),
    }


# ---------------------------------------------------------------------------
# Chart helpers (SVG + JSON payload) copied from the standalone terminal
# ---------------------------------------------------------------------------
TV_UP = "#0e8f62"
TV_DOWN = "#d24a41"


def _nice_step(span: float, target_ticks: int = 5) -> float:
    if span <= 0:
        return 1.0
    raw = span / max(1, target_ticks)
    magnitude = 10 ** math.floor(math.log10(raw))
    for multiple in (1.0, 2.0, 2.5, 5.0, 10.0):
        if raw <= multiple * magnitude:
            return multiple * magnitude
    return 10.0 * magnitude


def format_volume(value: float | None) -> str:
    amount = float(value or 0.0)
    if amount >= 1e9:
        return f"{amount / 1e9:.2f}B"
    if amount >= 1e6:
        return f"{amount / 1e6:.2f}M"
    if amount >= 1e3:
        return f"{amount / 1e3:.1f}K"
    return f"{amount:.0f}"


_format_volume = format_volume


def _chart_date_labels(day: date, timeframe: str) -> tuple[str, str]:
    short = day.strftime("%d %b '%y")
    long = day.strftime("%a, %d %b %Y")
    if timeframe == "1W":
        label = f"Week ending {long}"
    elif timeframe == "1M":
        label = f"Month ending {long}"
    else:
        label = f"{long} · 15:30 IST"
    return short, label


def build_chart_payload(series: list[IndicatorBar], timeframe: str) -> dict[str, Any]:
    """Build the JSON payload consumed by chart crosshair, legend and tooltip."""
    bars: list[dict[str, Any]] = []
    for bar in series:
        short, label = _chart_date_labels(bar.date, timeframe)
        bars.append(
            {
                "d": bar.date.isoformat(),
                "ds": short,
                "dt": label,
                "o": round(bar.open, 2),
                "h": round(bar.high, 2),
                "l": round(bar.low, 2),
                "c": round(bar.close, 2),
                "v": round(bar.volume or 0.0, 2),
                "rsi": round(bar.rsi, 2) if bar.rsi is not None else None,
                "ma": round(bar.rsi_ma, 2) if bar.rsi_ma is not None else None,
            }
        )
    return {"timeframe": timeframe, "bars": bars}


def chart_legend(series: list[IndicatorBar], timeframe: str) -> dict[str, Any]:
    """Server-rendered legend values (work without JavaScript)."""
    last = series[-1]
    prev_close = series[-2].close if len(series) > 1 else last.open
    change_pct = ((last.close - prev_close) / prev_close * 100.0) if prev_close else 0.0
    _, date_label = _chart_date_labels(last.date, timeframe)
    return {
        "date_label": date_label,
        "open": f"{last.open:,.2f}",
        "high": f"{last.high:,.2f}",
        "low": f"{last.low:,.2f}",
        "close": f"{last.close:,.2f}",
        "change": f"{change_pct:+.2f}%",
        "volume": format_volume(last.volume),
        "rsi": f"{last.rsi:.2f}" if last.rsi is not None else "—",
        "ma": f"{last.rsi_ma:.2f}" if last.rsi_ma is not None else "—",
        "up": last.close >= last.open,
        "change_up": change_pct >= 0,
    }


_chart_legend = chart_legend


def _line_segments(values: list[float | None], y_fn, x_fn) -> list[str]:
    segments: list[str] = []
    current: list[str] = []
    for idx, value in enumerate(values):
        if value is None:
            if len(current) >= 2:
                segments.append(" ".join(current))
            current = []
            continue
        clamped = max(0.0, min(100.0, float(value)))
        current.append(f"{x_fn(idx):.1f},{y_fn(clamped):.1f}")
    if len(current) >= 2:
        segments.append(" ".join(current))
    return segments


def build_chart_svg(
    series: list[IndicatorBar],
    width: int = 1040,
    height: int = 532,
    symbol: str = "",
    timeframe: str = "1D",
    price_label: str = "Price (adj) · INR",
) -> str:
    """Render a TradingView-style SVG: candlesticks, volume, RSI/SMA and axes."""
    if len(series) < 2:
        return (
            f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Not enough history for chart" '
            f'xmlns="http://www.w3.org/2000/svg"><rect width="{width}" height="{height}" rx="12" fill="#f4f2ec"/>'
            f'<text x="{width/2:.0f}" y="{height/2:.0f}" text-anchor="middle" fill="#787c71" font-size="14">'
            f'Not enough history for chart</text></svg>'
        )

    compact = height < 500
    left, right = 10.0, 76.0
    plot_w = width - left - right
    plot_right = left + plot_w
    price_top = 10.0 if compact else 14.0
    date_y = height - (14.0 if compact else 18.0)
    rsi_bot = height - (30.0 if compact else 38.0)
    rsi_h = 84.0 if compact else 112.0
    rsi_top = rsi_bot - rsi_h
    vol_h = 34.0 if compact else 42.0
    vol_bot = rsi_top - (10.0 if compact else 14.0)
    vol_top = vol_bot - vol_h
    price_bot = vol_top - (8.0 if compact else 12.0)
    price_h = price_bot - price_top

    n = len(series)
    step = plot_w / n
    body_w = max(2.0, min(12.0, step * 0.62))

    lows = [b.low if b.low > 0 else b.close for b in series]
    highs = [b.high if b.high > 0 else b.close for b in series]
    low, high = min(lows), max(highs)
    if high <= low:
        high = low + max(abs(low) * 0.01, 1.0)
    pad = (high - low) * 0.06
    low -= pad
    high += pad

    def x_center(idx: int) -> float:
        return left + (idx + 0.5) * step

    def y_price(value: float) -> float:
        return price_top + price_h - ((value - low) / (high - low) * price_h)

    def y_rsi(value: float) -> float:
        return rsi_bot - (value / 100.0 * rsi_h)

    parts: list[str] = []
    aria_bits = f"{symbol + ' ' if symbol else ''}{timeframe} candlestick and RSI chart"
    aria_label = f"{aria_bits}, {series[0].date.isoformat()} to {series[-1].date.isoformat()}"
    parts.append(
        f'<svg id="tvPriceChart" class="price-chart tv-svg" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{html_escape(aria_label)}" xmlns="http://www.w3.org/2000/svg" '
        f'data-left="{left}" data-plot-width="{plot_w}" data-price-top="{price_top}" '
        f'data-price-height="{price_h}" data-price-min="{low:.6f}" data-price-max="{high:.6f}" '
        f'data-rsi-top="{rsi_top}" data-rsi-height="{rsi_h}" data-width="{width}" data-height="{height}">'
    )
    parts.append(f'<rect width="{width}" height="{height}" rx="12" fill="#fbfaf7"/>')

    band_top, band_bottom = y_rsi(70), y_rsi(30)
    parts.append(
        f'<rect x="{left:.1f}" y="{band_top:.1f}" width="{plot_w:.1f}" height="{band_bottom - band_top:.1f}" fill="#f4f2ec"/>'
    )

    tick_step = _nice_step(high - low, 5)
    tick = math.ceil(low / tick_step) * tick_step
    ticks: list[float] = []
    while tick <= high + tick_step * 0.001 and len(ticks) < 24:
        ticks.append(tick)
        tick += tick_step
    for value in ticks:
        y = y_price(value)
        parts.append(
            f'<line x1="{left:.1f}" y1="{y:.1f}" x2="{plot_right:.1f}" y2="{y:.1f}" stroke="#efebe3" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{plot_right + 8:.1f}" y="{y + 3.4:.1f}" fill="#787c71" font-size="10">{value:,.2f}</text>'
        )

    tick_count = min(6, n)
    if tick_count <= 1:
        label_indices = [0]
    else:
        label_indices = sorted({round(i * (n - 1) / (tick_count - 1)) for i in range(tick_count)})
    for pos, idx in enumerate(label_indices):
        cx = x_center(idx)
        parts.append(
            f'<line x1="{cx:.1f}" y1="{price_top:.1f}" x2="{cx:.1f}" y2="{rsi_bot:.1f}" stroke="#f1eee7" stroke-width="1" stroke-dasharray="2 4"/>'
        )
        parts.append(
            f'<line x1="{cx:.1f}" y1="{rsi_bot:.1f}" x2="{cx:.1f}" y2="{rsi_bot + 4:.1f}" stroke="#cfcabe" stroke-width="1"/>'
        )
        anchor = "start" if pos == 0 else ("end" if pos == len(label_indices) - 1 else "middle")
        tx = left if pos == 0 else (plot_right if pos == len(label_indices) - 1 else cx)
        label = series[idx].date.strftime("%d %b '%y")
        parts.append(
            f'<text x="{tx:.1f}" y="{date_y:.1f}" text-anchor="{anchor}" fill="#787c71" font-size="10.5">{label}</text>'
        )

    parts.append(f'<line x1="{left:.1f}" y1="{vol_top - 5:.1f}" x2="{plot_right:.1f}" y2="{vol_top - 5:.1f}" stroke="#f1eee7" stroke-width="1"/>')
    parts.append(f'<line x1="{plot_right:.1f}" y1="{price_top:.1f}" x2="{plot_right:.1f}" y2="{rsi_bot:.1f}" stroke="#e3dfd5" stroke-width="1"/>')
    parts.append(f'<line x1="{left:.1f}" y1="{rsi_bot:.1f}" x2="{plot_right:.1f}" y2="{rsi_bot:.1f}" stroke="#e3dfd5" stroke-width="1"/>')

    for level in (30, 50, 70):
        y = y_rsi(level)
        parts.append(
            f'<line x1="{left:.1f}" y1="{y:.1f}" x2="{plot_right:.1f}" y2="{y:.1f}" stroke="#e3dfd5" stroke-width="1" stroke-dasharray="3 3"/>'
        )
        parts.append(
            f'<text x="{plot_right + 8:.1f}" y="{y + 3.4:.1f}" fill="#9a9d92" font-size="9.5">{level}</text>'
        )

    max_vol = max((b.volume or 0.0) for b in series) or 0.0
    for i, bar in enumerate(series):
        o = bar.open if bar.open > 0 else bar.close
        h = bar.high if bar.high > 0 else max(o, bar.close)
        l = bar.low if bar.low > 0 else min(o, bar.close)
        c = bar.close
        up = c >= o
        color = TV_UP if up else TV_DOWN
        cx = x_center(i)
        body_top = min(y_price(o), y_price(c))
        body_height = max(1.2, abs(y_price(o) - y_price(c)))
        parts.append(
            f'<g class="tv-candle {"tv-up" if up else "tv-down"}">'
            f'<line x1="{cx:.2f}" y1="{y_price(h):.2f}" x2="{cx:.2f}" y2="{y_price(l):.2f}" stroke="{color}" stroke-width="1.15"/>'
            f'<rect x="{cx - body_w / 2:.2f}" y="{body_top:.2f}" width="{body_w:.2f}" height="{body_height:.2f}" rx="0.6" fill="{color}"/>'
            f'</g>'
        )
        if max_vol > 0 and (bar.volume or 0) > 0:
            vol_height = max(0.8, (bar.volume / max_vol) * vol_h)
            parts.append(
                f'<rect class="tv-volume" x="{cx - body_w / 2:.2f}" y="{vol_bot - vol_height:.2f}" '
                f'width="{body_w:.2f}" height="{vol_height:.2f}" fill="{color}" fill-opacity="0.35"/>'
            )

    for segment in _line_segments([b.rsi for b in series], y_rsi, x_center):
        parts.append(
            f'<polyline class="tv-rsi-line" fill="none" stroke="#5551c4" stroke-width="1.7" stroke-linejoin="round" points="{segment}"/>'
        )
    for segment in _line_segments([b.rsi_ma for b in series], y_rsi, x_center):
        parts.append(
            f'<polyline class="tv-ma-line" fill="none" stroke="#b67a16" stroke-width="1.7" stroke-linejoin="round" points="{segment}"/>'
        )

    parts.append(f'<text x="{left + 6:.1f}" y="{price_top + 12:.1f}" fill="#9a9d92" font-size="9.5">{html_escape(price_label)}</text>')
    parts.append(f'<text x="{left + 6:.1f}" y="{vol_top + 11:.1f}" fill="#9a9d92" font-size="9.5">Volume</text>')
    parts.append(f'<text x="{left + 6:.1f}" y="{rsi_top + 12:.1f}" fill="#787c71" font-size="9.5">RSI(14) · SMA(14)</text>')

    last = series[-1]
    last_o = last.open if last.open > 0 else last.close
    last_color = TV_UP if last.close >= last_o else TV_DOWN
    last_y = y_price(last.close)
    parts.append(
        f'<line x1="{left:.1f}" y1="{last_y:.2f}" x2="{plot_right:.1f}" y2="{last_y:.2f}" stroke="{last_color}" stroke-width="1" stroke-dasharray="4 4" opacity="0.7"/>'
    )
    tag_w = 66.0
    tag_x = plot_right + 4.0
    parts.append(
        f'<rect x="{plot_right + 1:.1f}" y="{last_y - 9:.2f}" width="{right - 1:.1f}" height="18" fill="#fbfaf7"/>'
    )
    parts.append(f'<rect x="{tag_x:.1f}" y="{last_y - 9:.2f}" width="{tag_w:.1f}" height="18" rx="3" fill="{last_color}"/>')
    parts.append(
        f'<text x="{tag_x + tag_w / 2:.1f}" y="{last_y + 3.4:.2f}" text-anchor="middle" fill="#ffffff" font-size="9.5" font-weight="700">{last.close:,.2f}</text>'
    )

    parts.append(
        '<g id="tvCrosshair" class="tv-crosshair" display="none" pointer-events="none">'
        f'<line id="tvCrossV" x1="0" y1="{price_top:.1f}" x2="0" y2="{rsi_bot:.1f}" stroke="#5d6157" stroke-width="1" stroke-dasharray="4 4"/>'
        f'<line id="tvCrossH" x1="{left:.1f}" y1="0" x2="{plot_right:.1f}" y2="0" stroke="#5d6157" stroke-width="1" stroke-dasharray="4 4"/>'
        f'<rect id="tvDateBox" x="0" y="{rsi_bot + 5:.1f}" width="84" height="18" rx="3" fill="#1f221b"/>'
        f'<text id="tvDateText" x="0" y="{rsi_bot + 18:.1f}" text-anchor="middle" fill="#ffffff" font-size="10" font-weight="600"></text>'
        f'<rect id="tvPriceBox" x="{plot_right + 4:.1f}" y="0" width="66" height="18" rx="3" fill="#1f221b"/>'
        f'<text id="tvPriceText" x="{plot_right + 37:.1f}" y="0" text-anchor="middle" fill="#ffffff" font-size="9.5" font-weight="600"></text>'
        '</g>'
    )

    tip_lines = "".join(
        f'<text id="tvTip{i}" x="12" y="{22 + i * 18}" fill="#f2f0e8" font-size="10.5" '
        f'font-weight="{"700" if i == 0 else "400"}"></text>'
        for i in range(5)
    )
    parts.append(
        '<g id="tvTooltip" class="tv-tooltip" display="none" pointer-events="none">'
        '<rect id="tvTipBox" x="0" y="0" width="232" height="112" rx="8" fill="#161813" fill-opacity="0.96" stroke="#2b2e26"/>'
        + tip_lines
        + '</g>'
    )
    parts.append("</svg>")
    return "\n".join(parts)
