from datetime import date

import duckdb
import pyarrow as pa
import pytest

from src.config import Config

# Small in-memory sample with the columns of gold.obt_sales used by the report.
# Grain: one row per customer and order date, like the real model.
ROWS = [
    # order_date, customer_id, name, nation, region, segment, qty, tpv, net, cost
    (date(2023, 1, 10), 1, "Acme", "GERMANY", "EUROPE", "BUILDING", 10, 1000.0, 900.0, 600.0),
    (date(2023, 1, 20), 1, "Acme", "GERMANY", "EUROPE", "BUILDING", 5, 500.0, 450.0, 300.0),
    (date(2023, 2, 5), 2, "Birch", "FRANCE", "EUROPE", "MACHINERY", 20, 2000.0, 1800.0, 1000.0),
    (date(2024, 3, 1), 3, "Cobalt", "BRAZIL", "AMERICA", "BUILDING", 8, 800.0, 700.0, 500.0),
    (date(2024, 3, 2), 2, "Birch", "FRANCE", "EUROPE", "MACHINERY", 2, 200.0, 180.0, 100.0),
]

MONTH_NAMES = {1: "January", 2: "February", 3: "March"}


@pytest.fixture
def sales_table() -> pa.Table:
    columns = {
        "order_date": [], "order_year": [], "order_month": [], "order_month_name": [],
        "quarter": [], "week_of_year": [], "day_name": [], "is_weekend": [],
        "customer_id": [], "customer_name": [], "customer_nation_name": [],
        "customer_region_name": [], "market_segment_name": [], "revenue_quantity": [],
        "tpv_value": [], "net_revenue_value": [], "cost_value": [], "margin_value": [],
    }
    for d, cid, name, nation, region, segment, qty, tpv, net, cost in ROWS:
        columns["order_date"].append(d)
        columns["order_year"].append(d.year)
        columns["order_month"].append(d.month)
        columns["order_month_name"].append(MONTH_NAMES[d.month])
        columns["quarter"].append((d.month - 1) // 3 + 1)
        columns["week_of_year"].append(d.isocalendar()[1])
        columns["day_name"].append(d.strftime("%A"))
        columns["is_weekend"].append(d.weekday() >= 5)
        columns["customer_id"].append(cid)
        columns["customer_name"].append(name)
        columns["customer_nation_name"].append(nation)
        columns["customer_region_name"].append(region)
        columns["market_segment_name"].append(segment)
        columns["revenue_quantity"].append(qty)
        columns["tpv_value"].append(tpv)
        columns["net_revenue_value"].append(net)
        columns["cost_value"].append(cost)
        columns["margin_value"].append(net - cost)
    return pa.table(columns)


@pytest.fixture
def con(sales_table):
    connection = duckdb.connect()
    connection.register("sales", sales_table)
    yield connection
    connection.close()


@pytest.fixture
def config(monkeypatch, tmp_path) -> Config:
    monkeypatch.setenv("GCP_PROJECT_ID", "test-project")
    monkeypatch.setenv("TARGET", "test")
    monkeypatch.delenv("GCS_REPORT_BUCKET", raising=False)
    cfg = Config()
    cfg.output_dir = tmp_path / "output"
    return cfg
