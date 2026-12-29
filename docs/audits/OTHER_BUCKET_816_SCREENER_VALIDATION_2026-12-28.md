# OTHER bucket 816 — Screener validation and permanent fix (2026-12-28)

## Method

- Validated all **816 symbols** from `OTHER_BUCKET_816_20261224.csv` against current **Screener.in** company pages (fetched 2026-12-28).
- Parsed Screener `title="Industry"` / `title="Broad Industry"` labels; mapped them to the canonical 27-platform-sector taxonomy via `data/reference/mapping/industry_master.csv` plus explicit mappings for punctuation variants and missing Screener industries.
- Classified instruments as `STOCK` only when Screener returns an industry; instruments with no industry and an ETF/Exchange Traded/Bharat Bond name are `ETF`.
- Two stocks had no Screener industry field but are clearly NBFCs: `INCRDFIN` (Incred Holdings) and `VERITASFIN` (Veritas Finance) — manually verified as `FINANCIAL_SERVICES`.

## What was wrong with the attached classification

| Item | Attached file | Screener-verified result |
|---|---:|---:|
| Actual STOCK symbols | 592 | **446** |
| Actual ETF symbols | 224 | **370** |
| STOCK rows that were actually ETFs | — | **146** |
| STOCK sector agreed with Screener | — | **124 / 446 (27.8%)** |
| STOCK sector corrected from Screener | — | **322 / 446** |
| Attached `UNCLASSIFIED` actual stocks with a valid Screener sector | — | **209 / 226** (17 legitimately `OTHER`) |
| Stock rows with non-canonical labels (`POWER / ENERGY`, `FMCG / AGRI`, `UNCLASSIFIED`) | 328 | mapped to canonical sectors or instrument type |
| ETFs assigned to a sector/industry category | 224 | separated as instrument class, not sector constituents |

Main corrections among stocks:

- 11 `HEALTHCARE` rows are `PHARMA` (Screener `Pharmaceuticals` / `Biotechnology`).
- Several `CAPITAL_GOODS` rows are FMCG, textiles, metals, cement, chemicals or realty.
- `CAPITAL_GOODS` / `CHEMICALS` / `INFRASTRUCTURE` / `MEDIA` / `IT` contained multiple misclassified smallcaps.
- 146 rows marked `STOCK` are actually ETFs (e.g. `GROWWEV`, `MAKEINDIA`, `PSUBANK`, `MOMENTAL`, `BANKBETA`, `GROWWCHEM`).

## Validated result

- **446 STOCK** mapped to canonical platform sectors (all now in `company_classification_v5.csv`): 124 matched the attached sector (including 2 manually verified NBFCs without a Screener industry field: `INCRDFIN`, `VERITASFIN`), 322 corrected from Screener.
- **28 stocks initially mapped to `OTHER`** (Screener industries `Trading & Distributors`, `Diversified Commercial Services`, `Other Consumer Services`, `Distributors`). A second pass over their Screener company profiles reclassified **21** into real sectors; **7** business-services / pure-trading stocks remain `OTHER` (see below).
- **370 ETFs** recorded separately in `data/reference/etf_instruments.csv`:
  - Broad Market / Factor Index: 165
  - Sectoral / Thematic: 113
  - Liquid / Debt / Gilt: 41
  - Gold: 26
  - Silver: 20
  - International: 5
- ETFs are excluded from sector attribution, not dumped into `OTHER`.

## Platform fix applied

1. Added `data/reference/company_classification_screener_verified.csv` — 816-symbol verified reference with SCREENER_URL evidence.
2. Added `data/reference/etf_instruments.csv` — canonical 370-ETF exclusion registry.
3. Updated `data/reference/company_classification_v5.csv`:
   - before: 2,795 symbols (122 of the 816 present, 29 with different sector, 694 missing)
   - after: **3,119 symbols** (446 STOCK rows updated/added; 0 ETFs; 21 of the 28 `OTHER` stocks profile-reclassified on second pass)
4. Updated `data/reference/company_classification_v5_meta.json` with verification metadata.
5. Updated `engines/participant/sector_capital_flow_engine.py`:
   - uses `company_classification_v5.csv` (v4 legacy fallback), not v4-only;
   - excludes ETFs (registry + ETF symbol regex) before computing sector turnover weights;
   - added `--full-rebuild` flag for consistent history after classification changes.
6. Updated `engines/analytics/classification_refresh_engine.py`:
   - applies the Screener-verified overlay after NSE index refresh so future refreshes cannot regress these mappings;
   - excludes ETF rows from v5.
7. Rebuilt flow/rotation outputs with the fixed taxonomy:
   - `sector_capital_flows.csv`: 78,358 rows, 2016-01-04 → 2026-12-24 (full rebuild).
   - `sector_flow_scores.csv`: rebuilt.
   - `sector_rotation_intelligence.csv` / `sector_rotation_history.csv`: rebuilt (2026-12-24 snapshot).
   - Latest `OTHER`: **7 stocks**, ~0.006% market turnover (was 816 stocks, 15.95%).
   - Latest market turnover: ₹90,136 cr after excluding 370 ETFs from sector attribution.
8. Restarted backend DataLoader; `/api/sectors` verified 27 sectors, 20 NEUTRAL / 3 EARLY_ROTATION / 2 STRONG_ACCUMULATION / 2 PRICE_LED.

## Second pass — the 28 `OTHER` stocks

The initial Screener industry field for these 28 is generic (`Trading & Distributors`, `Diversified Commercial Services`, `Other Consumer Services`, `Distributors`). Reading each Screener company profile allowed 21 to be placed by primary business; 7 remain `OTHER`.

### Reclassified from `OTHER` (21)

| Symbol | Screener company | New sector | Reason |
|---|---|---|---|
| ELEVATE | Elevate Campuses | REALTY | Education infrastructure: student accommodation and K-12 school assets |
| DEVX | Dev Accelerator | REALTY | Flexible offices / coworking real estate services |
| MOTOGENFIN | Motor & General Finance | REALTY | Current income from letting/monetising owned real estate |
| FMNL | Future Market Networks | REALTY | Commercial unit leasing and market infrastructure |
| LEAPIND | Leap India | LOGISTICS | Supply-chain asset pooling (share/reuse) |
| MINALIND | Minal Industries | FMCG | Diamond-studded gold/silver jewellery manufacturing/export |
| BNAGROCHEM | BN Agrochem | FMCG | Edible oil, oil seeds, solvent extraction |
| CRAVATEX | Cravatex | FMCG | Branded sports goods, wellness and fitness equipment |
| ASIANTNE | Asian Tea & Exports | FMCG | Tea plantation, manufacturing and export |
| SAICAPI | Sai Capital | FINANCIAL_SERVICES | Dealing in shares, debentures and securities |
| MONOMARK | Monomark Engineering | CAPITAL_GOODS | Industrial O&M, metal fabrication, project execution |
| CFEL | Confidence Futuristic Energetech | CAPITAL_GOODS | CNG/LPG high-pressure cylinder manufacturing |
| SAKUMA | Sakuma Exports | AGRICULTURE | Bulk agricultural commodity trading/export |
| ANIKINDS | Anik Industries | DIVERSIFIED | Agri commodity trading + real estate development |
| OSWALAGRO | Oswal Agro Mills | DIVERSIFIED | Commodity trading + real estate + ICD/investments |
| ESSENTIA | Integra Essentia | DIVERSIFIED | Agro, textiles, infrastructure materials, energy materials |
| IBULLSLTD | Indiabulls Ltd | DIVERSIFIED | Real estate + stockbroking/lending/asset reconstruction |
| MKEXIM | M K Exim | DIVERSIFIED | Fabric exports + cosmetics distribution |
| PHOENXINTL | Phoenix International | DIVERSIFIED | Commercial property leasing + leather shoe uppers |
| METROGLOBL | Metroglobal | DIVERSIFIED | Chemicals/textiles/minerals/metals trading + realty |
| AKG | AKG Exim | DIVERSIFIED | Rice/agri commodity trading + metal scrap trading |

### Remaining in `OTHER` (7)

`QUESS`, `UDS`, `SIS`, `KRYSTAL`, `AARVI`, `SPECTSTM` are staffing/facility-management/security business services; `SHYAMTEL` is a pure trader of mobile accessories/home appliances. None fits one of the 26 specific sectors without stretching the taxonomy.

## Deliverables

- `docs/audits/STOCK_INSTRUMENT_INDUSTRY_816-v3.csv` — fixed 3-column list in the same format as the attached file.
- `docs/audits/OTHER_BUCKET_816_SCREENER_VALIDATION_2026-12-28.csv` — detailed validation with Screener name/industry/URL and status.
- `docs/audits/OTHER_BUCKET_816_SCREENER_VALIDATION_2026-12-28.md` — this report.

## Tests

`pytest tests/test_classification_refresh.py tests/test_sector_capital_flow_etf.py tests/test_sector_rotation_contract.py -q` → **12 passed**.
