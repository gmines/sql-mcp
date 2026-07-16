# Database Schema Context

This file is read by the SQL MCP server and provided to Claude before query generation.
Update it to match your actual schema — the more accurate it is, the better the queries.

---

## Core Tables

### dbo.Accounts
Client investment accounts.

| Column | Type | Notes |
|--------|------|-------|
| account_id | INT PK | Surrogate key |
| account_code | VARCHAR(20) | Human-readable code, e.g. `ACC-00142` |
| account_name | VARCHAR(100) | Client or fund name |
| account_type | VARCHAR(10) | `IMA` (individually managed), `FUND`, `PROP` (proprietary) |
| base_currency | CHAR(3) | ISO 4217, e.g. `USD`, `GBP`, `EUR` |
| is_active | BIT | Filter: always add `WHERE is_active = 1` unless looking at closed accounts |
| inception_date | INT | YYYYMMDD integer — convert with `CONVERT(date, CAST(inception_date AS VARCHAR), 112)` |

---

### dbo.Instruments
Master record for all tradeable securities.

| Column | Type | Notes |
|--------|------|-------|
| instr_id | INT PK | Surrogate key |
| ticker | VARCHAR(20) | Exchange ticker, e.g. `AAPL`, `TSLA` |
| isin | CHAR(12) | ISIN code |
| description | VARCHAR(200) | Full instrument name |
| asset_class | VARCHAR(10) | `EQ` (equity), `FI` (fixed income), `FX` (FX spot/forward), `CMDTY`, `CASH` |
| currency | CHAR(3) | Denomination currency |
| exchange | VARCHAR(10) | e.g. `NASDAQ`, `LSE`, `NYSE` |
| is_active | BIT | Exclude delisted instruments with `WHERE is_active = 1` |

---

### dbo.Holdings
Current positions — one row per account/instrument as of the latest valuation date.

| Column | Type | Notes |
|--------|------|-------|
| holding_id | INT PK | |
| account_id | INT FK→Accounts | |
| instr_id | INT FK→Instruments | |
| val_date | INT | Valuation date as YYYYMMDD |
| quantity | DECIMAL(18,6) | Signed: positive = long, negative = short |
| avg_cost | DECIMAL(18,6) | Average cost per unit in instrument currency |
| mkt_price | DECIMAL(18,6) | Latest market price |
| mkt_val_local | DECIMAL(18,2) | Market value in instrument currency |
| mkt_val_base | DECIMAL(18,2) | Market value converted to account base currency |
| unrealised_pnl | DECIMAL(18,2) | In base currency |
| weight_pct | DECIMAL(8,4) | % of account NAV |

**Common joins:**
```sql
Holdings h
JOIN Accounts a ON a.account_id = h.account_id
JOIN Instruments i ON i.instr_id = h.instr_id
```

**Typical filter:** `WHERE h.val_date = (SELECT MAX(val_date) FROM dbo.Holdings)` to get latest positions.

---

### dbo.Trades
Executed trade records (blotter).

| Column | Type | Notes |
|--------|------|-------|
| trade_id | INT PK | |
| account_id | INT FK→Accounts | |
| instr_id | INT FK→Instruments | |
| trade_date | INT | Trade date YYYYMMDD |
| settle_date | INT | Settlement date YYYYMMDD |
| side | CHAR(1) | `B` = buy, `S` = sell, `C` = cover (short buy), `SS` = short sell |
| quantity | DECIMAL(18,6) | Always positive; use `side` for direction |
| price | DECIMAL(18,6) | Execution price in instrument currency |
| notional_local | DECIMAL(18,2) | quantity × price |
| notional_base | DECIMAL(18,2) | Converted to account base currency |
| commission | DECIMAL(18,2) | Brokerage commission in base currency |
| broker | VARCHAR(50) | Broker/counterparty name |
| status | VARCHAR(10) | `PENDING`, `CONFIRMED`, `SETTLED`, `CANCELLED` — exclude cancelled with `status <> 'CANCELLED'` |
| trader | VARCHAR(50) | Trader name or ID |

---

### dbo.Prices
End-of-day price history for all instruments.

| Column | Type | Notes |
|--------|------|-------|
| price_id | INT PK | |
| instr_id | INT FK→Instruments | |
| price_date | INT | YYYYMMDD |
| close_price | DECIMAL(18,6) | Adjusted close |
| open_price | DECIMAL(18,6) | |
| high_price | DECIMAL(18,6) | |
| low_price | DECIMAL(18,6) | |
| volume | BIGINT | Share/contract volume; NULL for OTC instruments |
| source | VARCHAR(20) | Price source, e.g. `BLOOMBERG`, `REFINITIV`, `MANUAL` |

---

## Common Patterns

### Date handling
All dates are stored as INT in YYYYMMDD format. To use them in date arithmetic:
```sql
CONVERT(date, CAST(trade_date AS VARCHAR(8)), 112)
```
To get today as an INT:
```sql
CAST(CONVERT(VARCHAR(8), GETDATE(), 112) AS INT)
```

### Latest positions
```sql
SELECT * FROM dbo.Holdings
WHERE val_date = (SELECT MAX(val_date) FROM dbo.Holdings)
  AND quantity <> 0
```

### P&L by asset class (latest date)
```sql
SELECT i.asset_class, SUM(h.unrealised_pnl) AS total_pnl
FROM dbo.Holdings h
JOIN dbo.Instruments i ON i.instr_id = h.instr_id
WHERE h.val_date = (SELECT MAX(val_date) FROM dbo.Holdings)
GROUP BY i.asset_class
ORDER BY total_pnl DESC
```

### Recent trades for an account
```sql
SELECT t.trade_date, i.ticker, i.description, t.side, t.quantity, t.price, t.notional_base
FROM dbo.Trades t
JOIN dbo.Instruments i ON i.instr_id = t.instr_id
WHERE t.account_id = 42
  AND t.status <> 'CANCELLED'
  AND t.trade_date >= CAST(CONVERT(VARCHAR(8), DATEADD(day, -30, GETDATE()), 112) AS INT)
ORDER BY t.trade_date DESC
```
