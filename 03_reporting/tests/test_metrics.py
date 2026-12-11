import pytest

from src import metrics


def test_kpis(con):
    kpis = metrics.compute_kpis(con)

    assert kpis["total_orders"] == 5  # distinct (customer, date) pairs
    assert kpis["unique_customers"] == 3
    assert kpis["total_quantity"] == 45
    assert kpis["tpv"] == pytest.approx(4500.0)
    assert kpis["net_revenue"] == pytest.approx(4030.0)
    assert kpis["total_cost"] == pytest.approx(2500.0)
    assert kpis["total_margin"] == pytest.approx(1530.0)
    assert kpis["margin_pct"] == pytest.approx(37.97)


def test_kpis_margin_pct_is_zero_without_revenue(con):
    con.unregister("sales")
    con.execute(
        "CREATE TABLE sales AS SELECT 1 AS customer_id, DATE '2023-01-01' AS order_date, "
        "0 AS revenue_quantity, 0.0 AS tpv_value, 0.0 AS net_revenue_value, "
        "0.0 AS cost_value, 0.0 AS margin_value"
    )

    assert metrics.compute_kpis(con)["margin_pct"] == 0


def test_revenue_by_year(con):
    rows = metrics.compute_revenue_by_year(con)

    assert [r["order_year"] for r in rows] == [2023, 2024]
    assert rows[0]["gross_revenue"] == pytest.approx(3500.0)
    assert rows[0]["quantity"] == 35
    assert rows[1]["gross_revenue"] == pytest.approx(1000.0)
    assert rows[1]["margin"] == pytest.approx(280.0)


def test_revenue_by_month_is_chronological_with_period_label(con):
    rows = metrics.compute_revenue_by_month(con)

    assert [r["period"] for r in rows] == ["Jan 2023", "Feb 2023", "Mar 2024"]
    assert rows[0]["gross_revenue"] == pytest.approx(1500.0)
    assert rows[2]["net_revenue"] == pytest.approx(880.0)


def test_revenue_by_region_sorted_desc(con):
    rows = metrics.compute_revenue_by_region(con)

    assert [r["customer_region_name"] for r in rows] == ["EUROPE", "AMERICA"]
    assert rows[0]["gross_revenue"] == pytest.approx(3700.0)
    assert rows[0]["customers"] == 2
    assert rows[1]["customers"] == 1


def test_revenue_by_nation_sorted_desc(con):
    rows = metrics.compute_revenue_by_nation(con)

    assert [r["customer_nation_name"] for r in rows] == ["FRANCE", "GERMANY", "BRAZIL"]
    assert rows[0]["customer_region_name"] == "EUROPE"
    assert rows[0]["gross_revenue"] == pytest.approx(2200.0)


def test_top_customers_by_revenue_ranked(con):
    rows = metrics.compute_top_customers_by_revenue(con)

    assert [(r["rank"], r["customer_name"]) for r in rows] == [
        (1, "Birch"),
        (2, "Acme"),
        (3, "Cobalt"),
    ]
    assert rows[0]["gross_revenue"] == pytest.approx(2200.0)
    assert rows[0]["total_orders"] == 2


def test_top_customers_respects_top_n(con):
    assert len(metrics.compute_top_customers_by_revenue(con, top_n=2)) == 2
    assert len(metrics.compute_top_customers_by_quantity(con, top_n=1)) == 1


def test_top_customers_by_quantity_ranked(con):
    rows = metrics.compute_top_customers_by_quantity(con)

    assert [(r["rank"], r["customer_name"], r["quantity"]) for r in rows] == [
        (1, "Birch", 22),
        (2, "Acme", 15),
        (3, "Cobalt", 8),
    ]


def test_revenue_by_segment(con):
    rows = metrics.compute_revenue_by_segment(con)

    assert [r["market_segment_name"] for r in rows] == ["BUILDING", "MACHINERY"]
    assert rows[0]["gross_revenue"] == pytest.approx(2300.0)
    assert rows[0]["customers"] == 2
    assert rows[0]["quantity"] == 23
    assert rows[1]["gross_revenue"] == pytest.approx(2200.0)
