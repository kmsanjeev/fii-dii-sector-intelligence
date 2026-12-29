"""Vectorized options-chain microstructure calculations."""

from __future__ import annotations

from typing import Mapping, Tuple, Union

import numpy as np
import pandas as pd


OptionsChain = Union[pd.DataFrame, Mapping[str, object]]


def calculate_max_pain(
    options_chain: OptionsChain,
    strike_col: str = "strikePrice",
    call_oi_col: str = "callOpenInterest",
    put_oi_col: str = "putOpenInterest",
) -> Tuple[float, pd.DataFrame]:
    """Return the minimum-payout candidate strike and its payout profile.

    The candidate set is the unique strike set in the supplied chain. Calls
    and puts are aggregated by strike first, which also handles broker feeds
    containing duplicate rows. The payout matrix is NumPy-broadcasted; no
    Python iteration is used over chain rows.
    """
    if isinstance(options_chain, pd.DataFrame):
        chain = options_chain[[strike_col, call_oi_col, put_oi_col]].copy()
    elif isinstance(options_chain, Mapping):
        chain = pd.DataFrame(options_chain)
        missing = {strike_col, call_oi_col, put_oi_col}.difference(chain.columns)
        if missing:
            raise ValueError(f"options_chain is missing columns: {sorted(missing)}")
        chain = chain[[strike_col, call_oi_col, put_oi_col]]
    else:
        raise TypeError("options_chain must be a pandas.DataFrame or mapping")

    chain = chain.rename(columns={strike_col: "strike", call_oi_col: "call_oi", put_oi_col: "put_oi"})
    chain = chain.apply(pd.to_numeric, errors="coerce")
    chain = chain.replace([np.inf, -np.inf], np.nan).dropna(subset=["strike"])
    if chain.empty:
        raise ValueError("options_chain contains no valid strikes")

    chain[["call_oi", "put_oi"]] = chain[["call_oi", "put_oi"]].fillna(0.0).clip(lower=0.0)
    chain = chain.groupby("strike", as_index=False, sort=True)[["call_oi", "put_oi"]].sum()

    strikes = chain["strike"].to_numpy(dtype=np.float64)
    calls = chain["call_oi"].to_numpy(dtype=np.float64)
    puts = chain["put_oi"].to_numpy(dtype=np.float64)
    candidate = strikes[:, None]
    option_strikes = strikes[None, :]

    call_payout = np.maximum(candidate - option_strikes, 0.0) @ calls
    put_payout = np.maximum(option_strikes - candidate, 0.0) @ puts
    total_pain = call_payout + put_payout
    profile = pd.DataFrame(
        {
            "candidate_strike": strikes,
            "call_payout": call_payout,
            "put_payout": put_payout,
            "total_pain": total_pain,
        }
    )
    return float(strikes[int(np.argmin(total_pain))]), profile