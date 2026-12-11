import json
from datetime import datetime

import pytest

from src.config import Constants

EXPECTED_TABLES = {
    "customer",
    "lineitem",
    "nation",
    "orders",
    "part",
    "partsupp",
    "region",
    "supplier",
}

# TPC-H row counts at scale factor 0.001 (lineitem varies with dbgen, so it is
# only checked against the database itself).
EXPECTED_ROW_COUNTS = {
    "customer": 150,
    "nation": 25,
    "orders": 1500,
    "part": 200,
    "partsupp": 800,
    "region": 5,
    "supplier": 10,
}

KEY_COLUMN = {
    "customer": "c_custkey",
    "lineitem": "l_orderkey",
    "nation": "n_nationkey",
    "orders": "o_orderkey",
    "part": "p_partkey",
    "partsupp": "ps_partkey",
    "region": "r_regionkey",
    "supplier": "s_suppkey",
}


def _payloads(generator, table_name: str) -> list[dict]:
    return [json.loads(m) for m in generator.iterate_table_as_bytes(table_name)]


def test_config_reads_environment(config):
    assert config.scale_factor == 0.001
    assert config.gcp_project_id == "test-project"
    assert config.target == "test"
    assert config.batch_size == 100


def test_all_tpch_tables_are_generated(generator):
    assert set(generator.get_available_tables()) == EXPECTED_TABLES


@pytest.mark.parametrize("table_name,expected", sorted(EXPECTED_ROW_COUNTS.items()))
def test_row_counts_match_scale_factor(generator, table_name, expected):
    assert generator.get_table_row_count(table_name) == expected


def test_lineitem_is_populated(generator):
    assert generator.get_table_row_count("lineitem") > generator.get_table_row_count("orders")


@pytest.mark.parametrize("table_name", sorted(EXPECTED_TABLES))
def test_one_message_per_row_with_valid_json(generator, table_name):
    messages = list(generator.iterate_table_as_bytes(table_name))

    assert len(messages) == generator.get_table_row_count(table_name)
    for message in messages:
        assert isinstance(message, bytes)
        payload = json.loads(message.decode("utf-8"))
        assert set(payload) == {"data", "generated_at"}
        assert isinstance(payload["data"], dict)
        assert KEY_COLUMN[table_name] in payload["data"]


@pytest.mark.parametrize("table_name", sorted(EXPECTED_TABLES))
def test_generated_at_is_utc_iso_timestamp(generator, table_name):
    payload = next(iter(_payloads(generator, table_name)))

    parsed = datetime.strptime(payload["generated_at"], "%Y-%m-%dT%H:%M:%SZ")
    assert parsed.year >= 2024


def test_payload_columns_match_table_schema(generator):
    columns = {
        row[0]
        for row in generator.connection.execute("DESCRIBE orders").fetchall()
    }

    payload = next(iter(_payloads(generator, "orders")))

    assert set(payload["data"]) == columns


def test_customer_name_is_replaced_with_fake_company(generator):
    original_names = {
        row[0]
        for row in generator.connection.execute("SELECT c_name FROM customer").fetchall()
    }
    assert all(name.startswith("Customer#") for name in original_names)

    payloads = _payloads(generator, "customer")

    assert len(payloads) == EXPECTED_ROW_COUNTS["customer"]
    for payload in payloads:
        name = payload["data"]["c_name"]
        assert isinstance(name, str) and name
        assert not name.startswith("Customer#")


def test_customer_payload_keeps_other_columns(generator):
    payload = next(iter(_payloads(generator, "customer")))

    assert set(payload["data"]) == {
        "c_custkey",
        "c_name",
        "c_address",
        "c_nationkey",
        "c_phone",
        "c_acctbal",
        "c_mktsegment",
        "c_comment",
    }


def test_other_tables_keep_original_values(generator):
    # Only customer goes through the Faker template; nation names are untouched.
    names = {p["data"]["n_name"] for p in _payloads(generator, "nation")}

    assert "GERMANY" in names
    assert len(names) == EXPECTED_ROW_COUNTS["nation"]


def test_query_template_selection(generator):
    customer_query = generator._load_query("customer")
    default_query = generator._load_query("orders")

    assert "random_company" in customer_query
    assert "random_company" not in default_query
    assert "FROM orders AS t" in default_query
    assert (Constants.QUERIES_DIR / "customer.sql").exists()
    assert (Constants.QUERIES_DIR / "default.sql").exists()
