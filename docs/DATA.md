# Data Specification, Terms of Use & Manual Download Checklist

## 1. Core Principles
1. **Point-in-time strictness:** Every record stored in the India PIT database carries an explicit **`broadcast_ts`** (first exchange/press release timestamp in IST, `Asia/Kolkata`). A run for `trade_date` can only read records with `broadcast_ts <= YYYY-MM-DD 15:30:00+05:30` (NSE cash market close).
2. **Units & Fiscal Calendar:**
   - All monetary values stored canonically in **exact INR** (`float` / `Decimal`, converting from XBRL `decimals` / `unitRef` attributes like Lakhs or Crores at parse time).
   - Displayed to agents and in reports in **₹ crore** (`1 crore = 10,000,000 INR`), clearly labeled `(₹ Cr)`.
   - Indian Fiscal Year (**FY26 = 2025-04-01 to 2026-03-31**): Q1 = Apr–Jun, Q2 = Jul–Sep, Q3 = Oct–Dec, Q4 = Jan–Mar.
3. **Versions & Restatements:** Financial results are keyed by `(isin, period_end, scope, audited_flag, broadcast_ts)`—never overwritten in place. A later restated filing creates a new version; a historical run dated *before* the restatement sees only the original filing.
4. **No Prohibited Scraping:** Zero automated requests to `nseindia.com`, `screener.in`, or `bseindia.com` web pages.

---

## 2. Field-by-Field Data Inventory

| Category | Fields | Primary Source | Terms of Use Position | Publication Timestamp (`broadcast_ts`) | Fallback / Missing Behavior |
|---|---|---|---|---|---|
| **OHLCV Prices & Indicators** | Open, High, Low, Close (adjusted), Volume; RSI, MACD, Bollinger, SMA/EMA, ATR | Yahoo Finance (`yfinance`) — **local research use only** | Personal/educational research only; no redistribution. Never republished raw on public site. | Exchange session date (`15:30 IST` close); today's bar excluded until market close + settlement. | `NO_DATA_AVAILABLE` / `VendorUnavailableError` (upstream `ohlcv.py`). |
| **Corporate Actions** | Splits, bonus issues, dividends (ex-date, ratio/amount) | `yfinance` `Ticker.actions` (local) cross-checked against manually downloaded BSE corporate action CSV | Same as above for `yfinance`; BSE manual CSV for verification. | Ex-date / announcement date from BSE filing. | If absent, flag `"Corporate actions unverified; prices are split-adjusted by Yahoo"`. |
| **Quarterly & Annual Financial Results** | Revenue from operations, Other income, Total expenses, Finance costs, Depreciation, PBT, Tax, Net profit (PAT), Basic/Diluted EPS, Assets, Liabilities, Equity, Cash & Cash Equivalents, CFO | **Manually downloaded BSE XBRL `.xml` filings** (`data/inbox/xbrl_results/`) | SEBI-mandated public corporate disclosures downloaded manually by the user. | Exact exchange dissemination timestamp recorded in inbox manifest (`YYYY-MM-DDTHH:MM:SS+05:30`) or filing metadata. | **Never fall back to undated Yahoo statements** on historical runs. Return `"Financial results unavailable as of {trade_date}"`. |
| **Statement Metadata** | `scope` (`standalone` / `consolidated`), `audited` (`audited` / `unaudited`), `taxonomy` (`ind_as_general` / `banking`), `restated_from` | Parsed from XBRL instance tags + inbox manifest | Same as above. | Same as filing `broadcast_ts`. | Reject ingestion if `scope` or `broadcast_ts` is missing. |
| **Shareholding & Promoter Pledging** | Promoter & Promoter Group %, FII/FPI %, DII/MF %, Public %, **Promoter Shares Pledged (% of promoter holding & % of total equity)** | **Manually downloaded BSE Reg. 31 Shareholding Pattern XBRL `.xml`** + SAST Reg. 31 pledge notices (`data/inbox/shp/`) | SEBI-mandated public disclosures downloaded manually. | Exchange broadcast timestamp (within 21 days of quarter-end; 2 working days for SAST pledges). | Return `"Shareholding / pledge data unavailable as of {trade_date}"`. |
| **NSE Trading Calendar** | Trading holidays, special Muhurat sessions, weekend closures | Manually downloaded official NSE holiday list CSV/JSON (`data/reference/nse_holidays.csv`) | Single static reference table published annually by NSE; manually saved. | Annual circular date (published prior Dec). | Weekend-only calendar fallback + warning log. |
| **RBI Macro Policy & Inflation** | Policy Repo Rate, SDF/MSF, CRR/SLR, CPI Headline YoY, 10Y G-Sec yield, USD/INR reference rate | **RBI DBIE** (`data.rbi.org.in` CSV downloads) + **RBI Press Release RSS** | Public central bank data; free for research/reporting with RBI attribution. | Exact RBI press-release timestamp (`IST`) or DBIE release date (NOT reference month—e.g. Nov CPI is released ~Dec 12!). | `DATA_UNAVAILABLE` (optional macro category; never invent values). |
| **Dated India News (Company & Macro)** | Headline, publisher domain, URL, publication timestamp (UTC -> IST) | **GDELT DOC 2.0 API** (primary, historical back to 2017-01-01) | Free, keyless, unrestricted academic/commercial use with GDELT attribution. | `seendate` (`YYYYMMDDHHMMSS` UTC converted to IST). | Yahoo news (local only, recent window only) -> `coverage_gap` notice if historical window unreached. |
| **Social Sentiment (StockTwits / Reddit)** | Post counts, bullish/bearish tags, post text | StockTwits JSON API / Reddit RSS (`r/IndianStreetBets`, `r/IndiaInvestments`, `r/IndianStockMarket`) | Public unauthenticated endpoints with identified User-Agent; rate-limited. | Post `created_at` / `published` UTC timestamp. | **DISABLED BY DEFAULT (Phase 2 Audit):** Measured `0/10` valid Indian coverage (`10/10` `404` on `.NS` StockTwits and Indian Reddit RSS; bare `TCS`/`ITC` collide with non-Indian companies). `"social"` omitted from `india_default_analysts`. |
| **FII/DII Flows, ASM/GSM, F&O Ban** | Daily net FII/DII cash flow, surveillance stage, F&O ban list | **Deferred / Optional:** Only added if a dated, archival, ToS-compliant source is verified (e.g., manual NSDL FPI fortnightly/monthly CSV). | **Never** inject today's ASM/GSM or F&O ban list into a past-dated run. | Must have archival `as_of` date. | Omit from v1 if no clean dated archive exists; agents told explicitly `"FII/DII & surveillance lists not included in v1"`. |

---

## 3. Exact Manual Download Checklist (For User Inbox)

Because automated scraping of NSE and mass-scraping of BSE violate terms or risk IP/legal issues, official filings are placed manually into `data/inbox/` and ingested by `scripts/ingest_india_inbox.py`.

### Directory Layout (Git-ignored! Never commit raw downloaded files)
```
data/
  inbox/
    manifest.csv            # One row per downloaded file recording exact broadcast_ts!
    xbrl_results/           # BSE Financial Results XBRL (.xml)
    shp/                    # BSE Shareholding Pattern XBRL (.xml) & pledge notes
    rbi_macro/              # RBI DBIE CSV exports (repo rate, CPI, 10Y G-Sec, USD/INR)
    corporate_actions/      # BSE corporate actions CSV exports (optional cross-check)
  reference/
    nse_holidays.csv        # NSE yearly trading holidays (committed to repo)
    universe.json           # 10-stock metadata (committed to repo)
```

### Step-by-Step Filing Download Checklist (Per Ticker in Universe)
For each of the 10 tickers across the evaluation window (e.g., FY24–FY27 quarters):
1. **Navigate to BSE India (`https://www.bseindia.com`)** -> search company name -> **Financials -> Results** (or **Corporate Announcements -> Result**).
2. **Download Financial Results XBRL (`.xml`):**
   - Look for the **"XBRL"** icon/link next to each quarterly and annual result (both **Consolidated** and **Standalone**, prioritizing Consolidated where available).
   - **Record the exact `Date & Time of Dissemination` shown on BSE** (e.g., `2026-01-16T16:42:15+05:30`).
   - Save file as:
     `data/inbox/xbrl_results/{NSE_SYMBOL}_{FY_PERIOD}_{SCOPE}_{AUDITED}_{YYYYMMDD}.xml`
     Example: `RELIANCE_Q3FY26_CONSOL_UNAUDITED_20260116.xml`
3. **Download Shareholding Pattern XBRL (`.xml`):**
   - Go to **Shareholding Pattern** -> select each quarter -> click **XBRL** link.
   - Record exact dissemination timestamp.
   - Save file as:
     `data/inbox/shp/{NSE_SYMBOL}_SHP_{YYYYMMDD}_{BROADCAST_DATE}.xml`
     Example: `RELIANCE_SHP_20251231_20260120.xml`
4. **Metadata & Timestamps (`manifest.csv` OR NSE Corporate Filings CSVs):**
   - **Recommended shortcut (zero manual typing):** Download NSE **Integrated Filing - Financials CSV** (`CF-Integrated-Filing-equities-Integrated Filing- Financials-<SYMBOL>-*.csv`, covering 2025–2026) or **Financial Results CSV** (`CF-FR-equities-<SYMBOL>-*.csv`) and **Shareholding Pattern CSV** (`CF-Shareholding-Pattern-equities-<SYMBOL>-*.csv`) into `~/Downloads` or `data/inbox/`, and run `python -m scripts.inbox_status --claim-downloads` to move them, extract `Exchange Dissemination Time` / `Consolidated` / `Audited` / `Revision` flags, and list only missing XML links. Keep original `.xml` filenames (e.g. `INTEGRATED_FILING_INDAS_*_WEB.xml`, `BANKING_*.xml`).
   - **Alternative (`data/inbox/manifest.csv`):** Columns `filename,ticker,doc_type,period_end,scope,audited,broadcast_ts_ist,source_url` for BSE files or custom RBI/corporate-action CSVs.
   - Why exact dissemination timestamp is mandatory: if a filing came out at `16:42 IST` on `2026-01-16` (after `15:30 IST` close), a `2026-01-16` run **must not** see it; a `2026-01-19` (next trading day) run **may** see it.
5. **Run Ingestion & Validation:**
   - Execute `python scripts/ingest_india_inbox.py --verify`.
   - The script parses each XML, validates mandatory tags (`Revenue`, `PAT`, `EPS`, `PromoterHolding`, `PromoterPledged`), converts Lakhs/Crores to exact INR, checks `broadcast_ts_ist >= period_end`, and writes to the local SQLite PIT store. Any parse error or missing timestamp fails loudly.

---

## 4. Handling Missing Data & Provenance
- Every tool response from `india_xbrl`, `rbi_macro`, or `news_gdelt` appends a compact provenance footer:
  `[Source: BSE XBRL RELIANCE_Q3FY26_CONSOL_UNAUDITED_20260116.xml | Broadcast: 2026-01-16 16:42 IST | Scope: Consolidated]`
- If no filing exists with `broadcast_ts <= trade_date 15:30 IST`, the tool returns `NO_DATA_AVAILABLE: No verified Indian filing published on or before {trade_date} 15:30 IST.`
- Agents are explicitly instructed never to estimate, interpolate, or substitute Yahoo live figures.
