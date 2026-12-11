# GCP Serverless End-to-End Data Platform

A serverless data platform on Google Cloud, defined in Terraform: synthetic TPC-H data goes through Pub/Sub into Cloud Storage and BigQuery, dbt builds bronze, silver and gold layers, and a Python function renders an HTML sales report.

## Why

The goal is a complete data platform that runs on managed GCP services only, with no servers to operate. The data is generated inside the pipeline (TPC-H via DuckDB, plus Faker), so anyone with a GCP project can deploy and run it without API keys or access to a private data source.

## Architecture

```mermaid
flowchart LR
    subgraph ORCH["04_orchestration (Cloud Workflows)"]
        MW["transformation-master<br/>workflow"]
        IW["ingestion<br/>workflow"]
    end

    subgraph ING["01_ingestion"]
        CF["Cloud Functions<br/>(one per table)<br/>DuckDB tpch dbgen + Faker"]
    end

    PS["Pub/Sub<br/>one topic + subscription<br/>per table"]
    GCSB[("GCS bronze bucket<br/>Avro files")]
    BR["BigQuery bronze_dev<br/>BigLake external tables"]

    subgraph TR["02_transformation"]
        JOB["Cloud Run Job<br/>dbt"]
        SIL["silver<br/>staging + intermediate"]
        GLD["gold<br/>dim + fact + OBT"]
    end

    REP["03_reporting<br/>Cloud Function"]
    HTML[("GCS reporting bucket<br/>sales_report.html")]

    MW --> IW
    MW --> JOB
    IW --> CF
    CF -->|JSON messages| PS
    PS -->|Cloud Storage subscription| GCSB
    IW -->|create external tables| BR
    GCSB --- BR
    BR --> JOB
    JOB --> SIL --> GLD
    GLD --> REP
    REP --> HTML
```

Nothing in the repository triggers the reporting function automatically: the master workflow stops after the dbt job. You call the function's URL (output `reporting_function_url`) to produce a report.

## Components

| Stage | Directory | What it does | GCP services |
|---|---|---|---|
| Ingestion | [`01_ingestion/`](01_ingestion/) | One Python Cloud Function per TPC-H table (same source, selected by the `TPCH_TABLE_NAME` env var). It builds the TPC-H tables in an in-memory DuckDB database with `dbgen`, replaces `c_name` in `customer` with a Faker company name, wraps each row as JSON (`data` and `generated_at`), and publishes one Pub/Sub message per row. | Cloud Functions (2nd gen), Pub/Sub |
| Landing | `infrastructure/pubsub.tf`, `bigquery.tf` | There is no consumer code. Each table has a Pub/Sub topic and a Cloud Storage subscription that writes Avro files (with Pub/Sub metadata) to the bronze bucket under `<table>/`. The ingestion workflow then creates a BigQuery external table (BigLake connection, Avro, schema autodetect) over each prefix in the `bronze_<target>` dataset. | Pub/Sub, Cloud Storage, BigQuery |
| Transformation | [`02_transformation/`](02_transformation/) | dbt project run as a Cloud Run Job from a container built with Cloud Build. Bronze sources parse the JSON payload; silver holds staging views and intermediate tables; gold holds dimensions, a fact table and a one-big-table model. Silver and gold models use Iceberg catalogs (`catalogs.yml`) backed by GCS buckets. See also the [dbt project README](02_transformation/README.md), which is still the dbt starter text. | Cloud Run Jobs, Cloud Build, Artifact Registry, BigQuery, BigLake metastore |
| Reporting | [`03_reporting/`](03_reporting/) | Python Cloud Function. It reads `obt_sales` from the gold dataset into Arrow, computes KPIs and breakdowns (year, month, region, nation, segment, top customers) with DuckDB, renders a Jinja2 template and writes `sales_report.html` to a GCS bucket (or to `output/` when run locally without a bucket). | Cloud Functions (2nd gen), BigQuery, Cloud Storage |
| Orchestration | [`04_orchestration/`](04_orchestration/) | `ingestion.yaml`: calls the table functions in parallel (up to 8), waits for files in GCS, creates the external tables. `transformation-master.yaml`: runs the ingestion workflow, then the dbt Cloud Run Job, and polls each to completion. | Cloud Workflows |
| Infrastructure | [`infrastructure/`](infrastructure/) | Terraform for everything above (see the next section). | |

### dbt models

- **Bronze:** `models/bronze/sources.yml` declares the eight TPC-H tables (`customer`, `orders`, `lineitem`, `part`, `partsupp`, `supplier`, `nation`, `region`).
- **Silver:** `stg_*` models (one per table, views) and `int_calendar`, `int_lineitem_enriched`, `int_sales_metrics`.
- **Gold:** `dim_calendar`, `dim_customer`, `fact_sales` (customer by order date) and `obt_sales`.

### Terraform resources

Defined in `infrastructure/`:

- **APIs:** Cloud Functions, Cloud Build, Cloud Run, Pub/Sub, Storage, Artifact Registry, Workflows, BigQuery, BigQuery Connection, Data Catalog, BigQuery Data Policy.
- **Ingestion:** one Cloud Function per table in `tpch_tables`, a Pub/Sub topic and Cloud Storage subscription per table, and a service account for the functions.
- **Storage:** buckets for bronze, silver (dev and prod), gold (dev and prod), function source and reporting, each with a lifecycle delete rule.
- **BigQuery:** the `bronze_<target>` dataset and a BigLake connection.
- **Transformation:** an Artifact Registry repository, a Cloud Build step run through `gcloud builds submit` (a `null_resource`), a Cloud Run Job (4 CPU, 4 Gi, 1800 s timeout) and its service account.
- **Orchestration:** two Cloud Workflows (`ingestion-pipeline-<target>`, `transformation-master-<target>`) and a service account.
- **Reporting:** a Cloud Function and its service account.
- **Data masking:** a Data Catalog taxonomy and a `customer_name` policy tag, a BigQuery SQL masking routine (`mask_name`), and a data policy that applies it. `obt_sales` tags the customer name column with this policy tag.
- **IAM:** project and bucket role bindings for the service accounts above, the Cloud Build and compute default accounts, and the user running Terraform.

## Prerequisites

- A GCP project with billing enabled, and permission to enable APIs and manage IAM in it.
- [Terraform](https://developer.hashicorp.com/terraform/downloads) 1.0 or later (Google provider `~> 5.0`).
- The [`gcloud` CLI](https://cloud.google.com/sdk/docs/install), authenticated. Terraform calls it for `gcloud builds submit` and `gcloud workflows execute`, and the Google provider also needs credentials (for example `gcloud auth application-default login`).
- Optional, for local runs of a stage: [`uv`](https://docs.astral.sh/uv/) and Python 3.12 (each stage has a `pyproject.toml` and `uv.lock`).

## Deploy quickstart

The steps below come from `infrastructure/variables.tf`, `transformation.tf`, `workflows.tf` and `outputs.tf`. Check those files before relying on them.

1. Pick the project and authenticate:

   ```bash
   gcloud auth login
   gcloud auth application-default login
   gcloud config set project <your-project-id>
   ```

2. Review the variables in `infrastructure/variables.tf`. Only `project_id` has no default. The ones you are most likely to change:

   | Variable | Default | Purpose |
   |---|---|---|
   | `project_id` | none | GCP project ID |
   | `region` | `us-central1` | Region for all resources |
   | `target` | `dev` | Environment suffix on resource names |
   | `scale_factor` | `0.001` | TPC-H scale factor passed to the functions |
   | `batch_size` | `1000` | Publish batch size |
   | `execute_workflow` | `false` | Run the ingestion workflow at the end of `apply` |
   | `execute_transformation` | `false` | Run the dbt job at the end of `apply` |
   | `execute_transformation_master` | `false` | Run the full ingestion + dbt workflow at the end of `apply` |

3. Apply the Terraform. `*.tfvars` files are git-ignored, so you can keep your values in one:

   ```bash
   cd infrastructure
   terraform init
   terraform apply -var="project_id=<your-project-id>"
   ```

   `apply` also builds the dbt image with Cloud Build, so it needs `gcloud` to be working.

4. Point dbt at your policy tag. `02_transformation/dbt_project.yml` sets the variable `name_policy_tag` to a policy tag ID from the original author's project. After the first `apply`, take the value of the Terraform output `name_policy_tag`, put it in that variable, and rebuild the image. The image is only rebuilt automatically when `Dockerfile`, `pyproject.toml` or `uv.lock` change (see `transformation.tf`), so run the build command from that file yourself:

   ```bash
   cd ../02_transformation
   gcloud builds submit --project <your-project-id> \
     --tag <region>-docker.pkg.dev/<your-project-id>/transformation-dev/dbt-runner:latest
   ```

5. Run the pipeline. `terraform output workflow_execute_command` prints the command for the ingestion workflow. The full pipeline is the `transformation-master-<target>` workflow:

   ```bash
   gcloud workflows execute transformation-master-dev --location=us-central1 --project=<your-project-id>
   ```

   Setting `execute_transformation_master=true` on `apply` does the same.

6. Generate the report by calling the URL in the `reporting_function_url` output.

The committed dbt files are written for the `dev` target (`bronze_dev` in `sources.yml`, `-silver-dev` and `-gold-dev` buckets in `catalogs.yml`). Using another `target` needs changes there, and that path is untested.

## Tests

Each stage with Python code is its own `uv` project, with `pytest` in the `dev` dependency group. The tests run locally and in CI without GCP credentials, BigQuery, Pub/Sub or Cloud Storage.

```bash
cd 01_ingestion && uv sync --locked && uv run pytest      # or 02_transformation, 03_reporting
```

| Stage | What is tested |
|---|---|
| `01_ingestion/` | The TPC-H generator at scale factor 0.001 in in-memory DuckDB: the eight tables, row counts, one valid JSON payload per row (`data` and `generated_at`), the Faker replacement of `c_name` in `customer`, and the publisher and ingestion flow against a mocked Pub/Sub client. |
| `02_transformation/` | Static checks on the dbt YAML files: every model has an entry and at least one test, a uniqueness test on its key, and every `relationships` test points to an existing model and column. dbt is not run; the generic tests (`unique`, `not_null`, `relationships`, `dbt_utils.unique_combination_of_columns`) run with `dbt build` in the cloud. |
| `03_reporting/` | The metric queries over a small in-memory Arrow sample of `obt_sales` (DuckDB), and the HTML rendering of the Jinja2 template, with the GCS upload mocked. |

The GitHub Actions workflow `.github/workflows/tests.yml` runs `uv sync --locked` and `uv run pytest` for each of the three stages on every push and pull request.

## Repository layout

| Path | Contents |
|---|---|
| `01_ingestion/` | Cloud Function code (`main.py`, `src/`), SQL templates for the JSON payloads, `pyproject.toml` |
| `02_transformation/` | dbt project: models (bronze, silver, gold), macros, `catalogs.yml`, `profiles.yml`, `Dockerfile` |
| `03_reporting/` | Report Cloud Function (`main.py`, `src/`), HTML template |
| `04_orchestration/` | Cloud Workflows definitions (`ingestion.yaml`, `transformation-master.yaml`), templated by Terraform |
| `infrastructure/` | Terraform configuration |

## Design decisions and limits

- **Synthetic data only.** TPC-H is generated by DuckDB `dbgen`; the default scale factor is 0.001, so volumes are tiny. Customer names are fake company names from Faker. Nothing here has been sized or tested for real data volumes.
- **Pub/Sub straight to Cloud Storage.** Cloud Storage subscriptions write the Avro files, so there is no streaming job to run. File size and age are set by `pubsub_max_bytes` (1 MB) and `pubsub_max_duration` (60 s), so data lands in bronze with up to a minute of delay.
- **BigLake external tables for bronze.** Raw data stays in GCS and is queried in place; dbt reads it from the `bronze_<target>` dataset.
- **Staging keeps the latest record per key.** For example, `stg_customer` uses `QUALIFY ROW_NUMBER() ... ORDER BY loaded_at DESC`, so reruns of ingestion that add duplicate messages do not duplicate rows downstream.
- **Layered dbt project.** Staging models are views; everything else is a table. Silver and gold use Iceberg catalogs on BigLake metastore.
- **Column masking.** The customer name column is tagged with a policy tag and a data masking policy. The user who runs Terraform is granted the masked reader role.
- **Single dev target.** The dbt files and the `Dockerfile` handle `dev` and `prod`, but the committed configuration is set up for `dev`.
- **Open endpoints in dev.** When `target` is `dev`, Terraform grants `allUsers` the Cloud Run invoker role on the ingestion functions and the reporting function (comment in `iam.tf`: "for testing in dev"). Anyone with the URL can trigger them. Change this before using a shared or long-lived project.
- **No scheduler and no CI.** Nothing in the repository runs the pipeline on a schedule, and it has no automated tests beyond whatever `dbt test` finds in the model YAML files.

### Costs to watch

This is not a free-tier-only setup. Billable services include Cloud Build (the dbt image is built on an `e2-highcpu-8` machine), Cloud Run Jobs (4 CPU, 4 Gi), Cloud Functions, Pub/Sub, Cloud Storage, Artifact Registry and BigQuery queries. Functions are limited to one instance each and storage buckets have lifecycle delete rules, but the repository does not set any budget alert. With the default scale factor the data volume is small; the larger costs are likely to be repeated builds and runs. Check current GCP pricing before scaling `scale_factor`.

To remove everything, run `terraform destroy` from `infrastructure/`. Buckets and BigQuery datasets are created with `force_destroy` / `delete_contents_on_destroy`, so their contents are deleted too.

## License

No license yet.
