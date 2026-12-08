# Quant Portfolio API: Inverse-Volatility Allocation with ETL + FastAPI

A small backend that runs a daily **ETL job** (market data → risk-parity-style weights → SQL) and serves the results through a **REST API** with filtering, sorting and pagination. Packaged with Docker.

Self project · May 2026 · Shreyansh Tripathi

## What it does

```
APScheduler cron (00:01 daily)  ──┐
POST /api/v1/trigger-etl ─────────┤  (FastAPI BackgroundTasks, non-blocking)
                                  ▼
  Extract   yfinance, 3 months of daily prices for BTC-USD, ETH-USD, GLD
            3 attempts with exponential back-off (1 s, 2 s) for rate limits (HTTP 429)
  Transform daily returns → 30-day rolling volatility σ → weight_i = (1/σ_i) / Σ(1/σ_j)
            signal = BUY if weight > 0.35, else HOLD
  Load      SQLite via SQLAlchemy ORM (indexed id and ticker)
                                  ▼
GET /api/v1/weights  → filter · sort · paginate
```

**Inverse-volatility weighting** gives each asset an allocation proportional to 1/σ, so lower-risk assets get more capital. It is the simplest form of risk parity: it equalises risk contributions when assets are uncorrelated.

## API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/` | Health check |
| GET | `/api/v1/weights` | Stored allocations, with query parameters below |
| POST | `/api/v1/trigger-etl` | Run the ETL job now, in the background |

`/api/v1/weights` parameters:

| Parameter | Type | Notes |
| --- | --- | --- |
| `ticker`, `signal` | string | Exact-match filters, e.g. `signal=BUY` |
| `start_date`, `end_date` | ISO-8601 | Date-range filter (400 if start > end) |
| `sort_by` | `id` · `date` · `ticker` · `weight` · `signal` | Default `date` |
| `sort_order` | `asc` · `desc` | Default `desc` |
| `offset`, `limit` | int | Limit-offset pagination, `limit` ≤ 1000 |

Responses are validated by Pydantic models and include `total`, `returned` and the parameters used. The interactive docs are at `/docs` once the server is running.

```bash
curl "http://localhost:8000/api/v1/weights?signal=HOLD&sort_by=weight&sort_order=desc&limit=10"
```

## Run it

```bash
# local
pip install -r requirements.txt
uvicorn main:app --reload

# Docker
docker build -t quant-portfolio-api .
docker run -p 8000:8000 quant-portfolio-api
```

Tests run offline (market data is replaced by synthetic prices) and check the inverse-volatility weights, the ETL-to-API round trip, filters and the date-range validation:

```bash
pip install pytest httpx && pytest -q
```

If the scheduler fails to start with a timezone error, set `TZ` to an IANA name (e.g. `TZ=Asia/Kolkata`).

## Sample output

[`docs/sample_portfolio_metrics.pdf`](docs/sample_portfolio_metrics.pdf) shows one run of the weighting and signal logic over 70 daily prices. It was produced with **deterministic sample prices**, because Yahoo Finance was returning HTTP 429 at the time, so its Sharpe ratio and zero drawdown are artefacts of the sample data, not market performance.

## Files

```
main.py       database models, ETL pipeline, scheduler and FastAPI app
Dockerfile    python:3.10-slim image serving the app on port 8000
docs/         sample metrics report
tests/        offline API and ETL tests
```
