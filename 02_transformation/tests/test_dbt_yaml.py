"""Static checks on the dbt model YAML files.

dbt itself is not run here (it needs BigQuery); the generic tests declared in
these files are executed by `dbt build` in the cloud. These tests only make
sure the declarations stay present and consistent.
"""

import re
from pathlib import Path

import pytest
import yaml

PROJECT_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = PROJECT_DIR / "models"

UNIQUENESS_TESTS = {"unique", "dbt_utils.unique_combination_of_columns"}


def _test_name(test) -> str:
    return next(iter(test)) if isinstance(test, dict) else test


def _test_args(test) -> dict:
    if not isinstance(test, dict):
        return {}
    body = next(iter(test.values())) or {}
    return body.get("arguments", body)


def _load_models() -> dict[str, dict]:
    models = {}
    for path in sorted(MODELS_DIR.rglob("*.yml")):
        doc = yaml.safe_load(path.read_text())
        for model in (doc or {}).get("models", []):
            model["_path"] = path
            models[model["name"]] = model
    return models


MODELS = _load_models()


def _model_tests(model: dict) -> list:
    return list(model.get("data_tests") or [])


def _column_tests(model: dict) -> dict[str, list]:
    return {c["name"]: list(c.get("data_tests") or []) for c in model.get("columns") or []}


def _all_test_names(model: dict) -> set[str]:
    names = {_test_name(t) for t in _model_tests(model)}
    for tests in _column_tests(model).values():
        names |= {_test_name(t) for t in tests}
    return names


def test_yaml_files_parse_and_models_are_found():
    assert len(MODELS) >= 10
    for name in ("stg_customer", "stg_orders", "stg_lineitem", "fact_sales", "obt_sales"):
        assert name in MODELS


def test_every_sql_model_has_a_yaml_entry():
    sql_models = {p.stem for p in MODELS_DIR.rglob("*.sql")}

    assert sql_models - set(MODELS) == set()
    assert set(MODELS) - sql_models == set()


@pytest.mark.parametrize("model_name", sorted(MODELS))
def test_every_model_has_at_least_one_test(model_name):
    assert _all_test_names(MODELS[model_name]), f"{model_name} declares no data_tests"


@pytest.mark.parametrize("model_name", sorted(MODELS))
def test_every_model_has_a_uniqueness_test(model_name):
    # Primary key: a unique column or a unique combination of columns.
    assert _all_test_names(MODELS[model_name]) & UNIQUENESS_TESTS, (
        f"{model_name} has no unique or unique_combination_of_columns test"
    )


@pytest.mark.parametrize("model_name", sorted(MODELS))
def test_unique_columns_are_not_null(model_name):
    for column, tests in _column_tests(MODELS[model_name]).items():
        names = {_test_name(t) for t in tests}
        if "unique" in names:
            assert "not_null" in names, f"{model_name}.{column} is unique but not tested not_null"


@pytest.mark.parametrize("model_name", sorted(MODELS))
def test_unique_combination_columns_exist(model_name):
    model = MODELS[model_name]
    columns = set(_column_tests(model))
    for test in _model_tests(model):
        if _test_name(test) == "dbt_utils.unique_combination_of_columns":
            combo = _test_args(test)["combination_of_columns"]
            assert len(combo) >= 2
            assert set(combo) <= columns, f"{model_name}: unknown columns in {combo}"


def _relationships():
    for model_name, model in MODELS.items():
        for column, tests in _column_tests(model).items():
            for test in tests:
                if _test_name(test) == "relationships":
                    yield model_name, column, _test_args(test)


RELATIONSHIPS = list(_relationships())


def test_key_relationships_are_declared():
    declared = {(m, c, re.search(r"ref\('(\w+)'\)", a["to"]).group(1)) for m, c, a in RELATIONSHIPS}

    expected = {
        ("stg_orders", "customer_id", "stg_customer"),
        ("stg_lineitem", "order_id", "stg_orders"),
        ("stg_lineitem", "part_id", "stg_part"),
        ("stg_lineitem", "supplier_id", "stg_supplier"),
        ("stg_customer", "nation_id", "stg_nation"),
        ("stg_nation", "region_id", "stg_region"),
        ("fact_sales", "customer_id", "dim_customer"),
        ("obt_sales", "customer_id", "dim_customer"),
    }
    assert expected <= declared


@pytest.mark.parametrize("model_name,column,args", RELATIONSHIPS)
def test_relationship_targets_exist(model_name, column, args):
    match = re.fullmatch(r"ref\('(\w+)'\)", args["to"])
    assert match, f"{model_name}.{column}: 'to' must be a ref(...) of a model"
    target = match.group(1)

    assert target in MODELS, f"{model_name}.{column} points to unknown model {target}"
    assert args["field"] in _column_tests(MODELS[target]), (
        f"{model_name}.{column} points to unknown column {target}.{args['field']}"
    )
