# 02_transformation

dbt project (dbt-core and dbt-bigquery, Python 3.12) that builds the silver and gold layers on BigQuery. In the deployed platform it runs as a Cloud Run Job from the `Dockerfile` in this directory; see the [root README](../README.md) for the whole pipeline.

## Layout

| Path | Contents |
|---|---|
| `models/bronze/sources.yml` | The eight TPC-H source tables in the `bronze_dev` dataset |
| `models/silver/` | `stg_*` staging views and `int_*` intermediate tables |
| `models/gold/` | `dim_calendar`, `dim_customer`, `fact_sales`, `obt_sales` |
| `catalogs.yml` | Iceberg catalogs on BigLake metastore (`gs://<project>-silver-dev`, `gs://<project>-gold-dev`) |
| `profiles.yml` | BigQuery profile using OAuth |
| `tests/` | `pytest` checks on the model YAML files; they do not run dbt |

## Configuration

All values come from environment variables, so nothing project-specific is committed.

| Variable | Required | Purpose |
|---|---|---|
| `GCP_PROJECT_ID` | yes | GCP project holding the datasets and buckets |
| `GCP_REGION` | no (`us-central1`) | BigQuery location in `profiles.yml` |
| `DBT_NAME_POLICY_TAG` | for real builds | Full resource name of the policy tag on `obt_sales.customer_name`. Terraform sets it on the Cloud Run job from its `name_policy_tag` output. |
| `DBT_EMAIL_POLICY_TAG` | for real builds | Same, for `obt_sales.customer_email_address`. Terraform does not create this tag; see the root README. |

Without the two policy tag variables the project still parses, using the fake placeholders in `dbt_project.yml` (`vars`). BigQuery rejects those placeholders when `obt_sales` is built.

## Run

```bash
uv sync --locked
export GCP_PROJECT_ID=<your-project-id>
uv run dbt deps
uv run dbt parse --profiles-dir .   # offline check that the project compiles
uv run pytest                       # YAML checks, no GCP access
```

`dbt run` and `dbt build` need BigQuery access and the Terraform-created buckets, so run them through the Cloud Run job unless you have set that up yourself.
