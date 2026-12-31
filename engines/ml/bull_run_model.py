"""
Bull Run ML Model — Phase 12C
LightGBM + XGBoost ensemble for multi-label bull run probability.
Replaces the rule-based scoring from Phase 8B with learned weights.

Target: label_enc (0=MARKDOWN, 1=NEUTRAL, 2=ACCUMULATION, 3=WATCHLIST, 4=EMERGING, 5=BULL_RUN)
        treated as ordinal regression (predict each class probability, return weighted score)
        [Phase V-DATA: taxonomy fixed to match bull_run_probability_engine.py's actual
        output labels -- the previous AVOID/STRONG_CANDIDATE scheme no longer exists in
        production, so those classes and everything mapped to them (BULL_RUN, ACCUMULATION,
        MARKDOWN rows) were silently training as NEUTRAL]

Ensemble: 0.6 * LightGBM + 0.4 * XGBoost (LightGBM typically wins on tabular financial data)

SHAP: computed for top 100 predictions to explain what drove the score.
"""

import shutil
import json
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

ML_DIR = cfg.INTELLIGENCE_DIR / "ml_features"
FEATURE_MATRIX = ML_DIR / "feature_matrix.parquet"
MODEL_DIR = ML_DIR / "models"
SCORES_PATH = cfg.INTELLIGENCE_DIR / "ml_bull_run_scores.csv"
SHAP_PATH   = cfg.INTELLIGENCE_DIR / "ml_shap_values.csv"

FEATURE_COLS = [
    # Phase 8B component scores (composite bull_run_score excluded -- circular)
    "price_score", "sector_flow_score", "deal_score", "corporate_score", "regime_multiplier",
    # Price momentum
    "ret_30d", "ret_90d", "ret_365d", "vol_ratio", "sector_rel_30d",
    # Sector snapshot
    "sector_combined_score", "rotation_signal_enc",
    # Sector rolling flows (5D/20D/60D)
    "sec_FII_5d", "sec_FII_20d", "sec_FII_60d",
    "sec_DII_5d", "sec_DII_20d", "sec_DII_60d",
    "sec_smart_money", "sec_retail_score",
    # Participant regime (market-wide)
    "part_FII_flow", "part_DII_flow", "part_smart_money", "regime_enc",
    # Fundamentals
    "mkt_cap_enc", "fund_promoter_pct", "fund_fii_pct", "fund_dii_pct",
    # Shareholding pattern (latest quarter)
    "shp_promoter_pct", "shp_fii_pct", "shp_dii_pct",
    # Index membership
    "index_count",
    # Corporate actions 12M
    "div_count_12m", "has_buyback_12m", "has_bonus_12m",
    # Institutional signals
    "corp_confidence", "deal_net_cr",
    # Phase 18C — Announcement intelligence
    "ann_score_30d", "high_signal_30d", "distinct_types_30d",
    "ann_velocity_30d", "order_wins_6m", "spurt_count_30d", "distress_30d",
    # Phase F — Alt-data intelligence (was in feature_matrix.parquet but
    # never wired into training until Phase V-DATA closed the gap)
    "theme_score_max", "theme_purity_max",
    "news_sentiment_7d", "insider_score",
    "concall_guidance_score", "concall_sentiment_score",
    # Phase G — Multi-signal consensus
    "consensus_score",
    # Phase 12A — enriched fundamentals + valuation + technical + F&O
    "opm_pct", "roce_pct", "sales_growth_3y",
    "pe_ratio_log", "roe_pct", "valuation_label_enc",
    "yoy_revenue_pct", "yoy_profit_pct",
    "vs_dma_200", "trend_signal_enc", "fno_oi_signal_enc",
    # Phase 12B — technical strategy pattern features
    "rsi_14", "rsi_zone_enc", "macd_hist", "macd_signal_enc",
    "bb_pct_b", "bb_squeeze", "adx_14", "adx_trending",
    # Phase 12C — forward return probability (true supervised signal)
    "forward_return_score",
    # Phase V-DATA — volume/delivery quality, shareholding trend,
    # management tone, astro sector signal
    "rvol", "rs_30d_vs_nifty", "delivery_5d_pct",
    "promoter_delta", "fii_delta", "dii_delta", "conviction_signal_enc",
    "ai_tone_score", "management_score", "management_label_enc",
    "astro_score",
    # Phase ASTRO-FIX — per-stock natal chart signal (distinct from the
    # sector-level astro_score above)
    "kundli_score", "kundli_yoga_score", "kundli_yoga_count", "kundli_dasha_benefic",
]

# Ordinal weights for weighted score:
# MARKDOWN=0, NEUTRAL=20, ACCUMULATION=40, WATCHLIST=60, EMERGING=80, BULL_RUN=100
LABEL_WEIGHTS = np.array([0, 20, 40, 60, 80, 100])
LABEL_NAMES = np.array(["MARKDOWN", "NEUTRAL", "ACCUMULATION", "WATCHLIST", "EMERGING", "BULL_RUN"])
MIN_TRAINING_DATES = 10


def validate_training_panel(df: pd.DataFrame) -> str | None:
    """Require a multi-date point-in-time panel before any temporal training."""
    date_col = next((c for c in ("as_of_date", "date", "snapshot_date", "ref_date") if c in df.columns), None)
    if date_col is None:
        return "missing date/as_of_date column (snapshot matrix cannot be temporally validated)"
    dates = pd.to_datetime(df[date_col], errors="coerce").dropna().dt.normalize().nunique()
    if dates < MIN_TRAINING_DATES:
        return (
            f"only {dates} unique date(s) in training panel; need >= {MIN_TRAINING_DATES} "
            "point-in-time dates for leakage-free TimeSeriesSplit"
        )
    return None


def _align_multiclass_proba(proba: np.ndarray, classes, n_classes: int = 6) -> np.ndarray:
    """Place a model's probability columns into fixed class-index order 0..n-1."""
    proba = np.asarray(proba, dtype=float)
    aligned = np.zeros((proba.shape[0], n_classes), dtype=float)
    if proba.ndim == 1:
        proba = proba.reshape(1, -1)
    for j, cls in enumerate(list(classes)):
        try:
            idx = int(cls)
        except (TypeError, ValueError):
            continue
        if 0 <= idx < n_classes and j < proba.shape[1]:
            aligned[:, idx] = proba[:, j]
    return aligned





class BullRunMLModel:
    """
    LightGBM + XGBoost ensemble for bull run multi-class scoring.
    """

    def __init__(self):
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        self.lgbm_path = MODEL_DIR / "bull_run_lgbm.txt"
        self.xgb_path  = MODEL_DIR / "bull_run_xgb.json"
        self.meta_path = MODEL_DIR / "bull_run_meta.json"

    def run(self) -> bool:
        try:
            import lightgbm as lgb
            import xgboost as xgb
            from sklearn.model_selection import TimeSeriesSplit
            import shap
        except ImportError:
            logger.error("[BullRunML] lightgbm, xgboost or shap not installed")
            return False

        logger.info("[BullRunML] Starting training")

        if not FEATURE_MATRIX.exists():
            raise FileNotFoundError(f"Run feature_engineering.py first: {FEATURE_MATRIX}")

        df = pd.read_parquet(FEATURE_MATRIX)
        panel_error = validate_training_panel(df)
        if panel_error:
            logger.error("[BullRunML] Training refused: %s", panel_error)
            return False
        date_col = next(c for c in ("as_of_date", "date", "snapshot_date", "ref_date") if c in df.columns)
        df = df.assign(_panel_date=pd.to_datetime(df[date_col], errors="coerce")).sort_values(
            ["_panel_date", "symbol"] if "symbol" in df.columns else ["_panel_date"]
        ).reset_index(drop=True)
        X, y, symbols = self._prepare(df)
        n_classes = 6

        # LightGBM
        lgbm_model = lgb.LGBMClassifier(
            n_estimators=300,
            num_leaves=31,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            min_child_samples=20,
            objective="multiclass",
            num_class=n_classes,
            random_state=42,
            verbose=-1,
        )
        lgbm_model.fit(X, y)

        # XGBoost
        xgb_model = xgb.XGBClassifier(
            n_estimators=200,
            max_depth=5,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            objective="multi:softprob",
            num_class=n_classes,
            random_state=42,
        )
        xgb_model.fit(X, y)

        self._save_models(lgbm_model, xgb_model, X.columns.tolist(), n_classes)

        # Ensemble scoring with class-index alignment (models may see a class subset)
        lgbm_proba = _align_multiclass_proba(lgbm_model.predict_proba(X), getattr(lgbm_model, "classes_", range(6)))
        xgb_proba  = _align_multiclass_proba(xgb_model.predict_proba(X), getattr(xgb_model, "classes_", range(6)))
        weights = LABEL_WEIGHTS
        ensemble_proba = 0.6 * lgbm_proba + 0.4 * xgb_proba
        ml_score = (ensemble_proba * weights).sum(axis=1)

        predicted_label = LABEL_NAMES[ensemble_proba.argmax(axis=1)]

        scores_df = pd.DataFrame({
            "symbol":          symbols,
            "ml_bull_run_score": np.round(ml_score, 2),
            "ml_label":        predicted_label,
        })
        for i, col in enumerate(["prob_MARKDOWN", "prob_NEUTRAL", "prob_ACCUMULATION",
                                  "prob_WATCHLIST", "prob_EMERGING", "prob_BULL_RUN"]):
            if i < ensemble_proba.shape[1]:
                scores_df[col] = np.round(ensemble_proba[:, i], 4)

        self._save_scores(scores_df)

        # SHAP for top 100 symbols
        try:
            top_idx = scores_df.nlargest(100, "ml_bull_run_score").index
            X_top = X.iloc[top_idx]
            explainer = shap.TreeExplainer(lgbm_model)
            shap_vals = explainer.shap_values(X_top)
            arr = np.array(shap_vals)
            # Multiclass LGBM returns (n_samples, n_features, n_classes) -- collapse class dim
            if arr.ndim == 3:
                shap_arr = np.abs(arr).mean(axis=2)
            elif arr.ndim == 2:
                shap_arr = np.abs(arr)
            else:
                shap_arr = np.abs(arr).mean(axis=0)
            shap_df = pd.DataFrame(shap_arr, columns=X.columns)
            shap_df.insert(0, "symbol", symbols.iloc[top_idx].values)
            tmp = SHAP_PATH.with_suffix(".tmp.csv")
            shap_df.to_csv(tmp, index=False)
            shutil.move(str(tmp), str(SHAP_PATH))
            logger.info(f"[BullRunML] SHAP values saved for top 100 symbols")
        except Exception as e:
            logger.warning(f"[BullRunML] SHAP computation failed (non-critical): {e}")

        logger.info(f"[BullRunML] Scored {len(scores_df)} symbols")
        return True

    def _prepare(self, df: pd.DataFrame):
        available = [c for c in FEATURE_COLS if c in df.columns]
        missing = set(FEATURE_COLS) - set(available)
        if missing:
            logger.warning("[BullRunML] Features not in matrix (source not yet available): %s", sorted(missing))
        X = df[available].copy()
        # NaN passed directly -- LightGBM and XGBoost both learn the missing-value branch natively.
        # Do NOT fillna(median) as it would destroy the signal in sparse features (index_count 79% null,
        # deal_net_cr 90% null) where absence IS the information.
        y = df["label_enc"].fillna(1).astype(int).values
        symbols = df["symbol"]
        logger.info("[BullRunML] %d features, %d samples, %d NaN cells",
                    len(available), len(y), X.isnull().sum().sum())
        return X, y, symbols

    def _save_models(self, lgbm, xgb, feature_names, n_classes):
        lgbm.booster_.save_model(str(self.lgbm_path))
        xgb.save_model(str(self.xgb_path))
        meta = {
            "model_type":   "LightGBM (0.6) + XGBoost (0.4) ensemble",
            "target":       "label_enc (0=MARKDOWN ... 5=BULL_RUN)",
            "n_classes":    n_classes,
            "feature_names": feature_names,
            "lgbm_estimators": 300,
            "xgb_estimators":  200,
            "trained_at":   pd.Timestamp.now().isoformat(),
        }
        with open(self.meta_path, "w") as f:
            json.dump(meta, f, indent=2)
        logger.info(f"[BullRunML] Models saved to {MODEL_DIR}")

    def _save_scores(self, df: pd.DataFrame):
        tmp = SCORES_PATH.with_suffix(".tmp.csv")
        df.to_csv(tmp, index=False)
        shutil.move(str(tmp), str(SCORES_PATH))
        logger.info(f"[BullRunML] Scores saved: {SCORES_PATH}")


if __name__ == "__main__":
    engine = BullRunMLModel()
    engine.run()
    df = pd.read_csv(SCORES_PATH)
    print(f"Scored {len(df)} symbols")
    print(df.nlargest(10, "ml_bull_run_score")[["symbol", "ml_bull_run_score", "ml_label"]])
