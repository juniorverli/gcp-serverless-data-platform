import re
from unittest.mock import MagicMock, patch

from src import metrics
from src.renderer import render_report, save_report


def _report_data(con) -> dict:
    return {
        "generated_at": "2024-01-02 03:04:05",
        "kpis": metrics.compute_kpis(con),
        "revenue_by_year": metrics.compute_revenue_by_year(con),
        "revenue_by_month": metrics.compute_revenue_by_month(con),
        "revenue_by_region": metrics.compute_revenue_by_region(con),
        "revenue_by_nation": metrics.compute_revenue_by_nation(con),
        "top_customers_revenue": metrics.compute_top_customers_by_revenue(con),
        "top_customers_quantity": metrics.compute_top_customers_by_quantity(con),
        "revenue_by_segment": metrics.compute_revenue_by_segment(con),
    }


def test_render_report_produces_html_with_metrics(config, con):
    html = render_report(config, _report_data(con))

    assert html.lstrip().lower().startswith("<!doctype html")
    assert "</html>" in html
    assert "2024-01-02 03:04:05" in html
    # KPI values go through the currency and number filters.
    assert "$4,500.00" in html
    assert "$4,030.00" in html
    assert "37.97%" in html
    # Tables list customers, regions, nations and segments.
    for text in ("Birch", "Acme", "Cobalt", "EUROPE", "AMERICA", "FRANCE", "MACHINERY"):
        assert text in html
    # No unrendered Jinja syntax is left behind.
    assert "{{" not in html and "{%" not in html


def test_render_report_embeds_chart_data_as_json(config, con):
    html = render_report(config, _report_data(con))

    assert re.search(r"const yearData = \[.*\"order_year\": ?2023", html)
    assert "Jan 2023" in html


def test_currency_and_number_filters(config):
    html = render_report(
        config,
        {
            "generated_at": "now",
            "kpis": {
                "total_orders": 1, "unique_customers": 1, "total_quantity": 1234567,
                "tpv": 1234.5, "net_revenue": 0, "total_cost": 0, "total_margin": 0,
                "margin_pct": 0,
            },
            "revenue_by_year": [], "revenue_by_month": [], "revenue_by_region": [],
            "revenue_by_nation": [], "top_customers_revenue": [],
            "top_customers_quantity": [], "revenue_by_segment": [],
        },
    )

    assert "1,234,567" in html
    assert "$1,234.50" in html


def test_save_report_writes_local_file_without_bucket(config):
    path = save_report(config, "<html>ok</html>")

    assert path == str(config.output_dir / "sales_report.html")
    assert (config.output_dir / "sales_report.html").read_text() == "<html>ok</html>"


def test_save_report_uploads_to_gcs_when_bucket_set(config):
    config.gcs_bucket = "my-bucket"
    with patch("src.renderer.storage.Client") as client_cls:
        blob = MagicMock()
        client_cls.return_value.bucket.return_value.blob.return_value = blob

        path = save_report(config, "<html>ok</html>")

    assert path == "gs://my-bucket/sales_report.html"
    client_cls.return_value.bucket.assert_called_once_with("my-bucket")
    blob.upload_from_string.assert_called_once_with("<html>ok</html>", content_type="text/html")
    assert not config.output_dir.exists()
