"""Offline tests: market data is replaced by synthetic prices, so no network is needed.

    pip install pytest httpx && pytest -q
"""
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # main.py creates ./quant_data.db in the working directory
    sys.modules.pop("main", None)
    import main
    from fastapi.testclient import TestClient

    def fake_download(tickers, **kwargs):
        rng = np.random.default_rng(0)
        idx = pd.bdate_range("2026-01-01", periods=70)
        vols = {"BTC-USD": 0.035, "ETH-USD": 0.045, "GLD": 0.009}
        close = pd.DataFrame({t: 100 * np.exp(np.cumsum(rng.normal(0, vols[t], len(idx)))) for t in tickers}, index=idx)
        return pd.concat({"Adj Close": close, "Close": close}, axis=1)

    monkeypatch.setattr(main.yf, "download", fake_download)
    with TestClient(main.app) as c:
        yield c, main


def test_weights_are_inverse_volatility(client):
    _, main = client
    w = main.calculate_inverse_vol_weights(["BTC-USD", "ETH-USD", "GLD"])
    assert abs(sum(w.values()) - 1) < 1e-9
    assert w["GLD"] > w["BTC-USD"] > w["ETH-USD"]  # lowest volatility gets the largest weight


def test_etl_then_query(client):
    c, main = client
    main.run_etl_job()
    r = c.get("/api/v1/weights", params={"sort_by": "weight", "sort_order": "desc"})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 3
    rows = body["results"] if "results" in body else body[next(k for k in body if isinstance(body[k], list))]
    assert rows[0]["ticker"] == "GLD" and rows[0]["signal"] == "BUY"
    assert c.get("/api/v1/weights", params={"signal": "HOLD"}).json()["total"] == 2


def test_bad_date_range_is_rejected(client):
    c, _ = client
    r = c.get("/api/v1/weights", params={"start_date": "2026-02-01", "end_date": "2026-01-01"})
    assert r.status_code == 400


def test_health_and_trigger(client):
    c, _ = client
    assert c.get("/").status_code == 200
    assert c.post("/api/v1/trigger-etl").status_code in (200, 202)
