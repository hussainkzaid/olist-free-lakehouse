# Olist Free Lakehouse: Cloud Retail Data Lake & Warehouse (DEPI Project 3)

An end-to-end data platform for the [Olist Brazilian e-commerce dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce),
built with free tools only: **no Azure, no credit card, $0 to run**. It covers the full brief (data lake zones,
PySpark, serverless SQL, star schema, warehouse, data quality, access control, monitoring, Delta + Z-order) and adds
incremental loading, CI/CD and an AI model that predicts late deliveries.

![Architecture](docs/architecture.png)

Every tool in the stack, by layer: [`docs/full_tool_stack.png`](docs/full_tool_stack.png)

The illustrated guide in [`docs/Project3_Free_Lakehouse_Guide.pdf`](docs/Project3_Free_Lakehouse_Guide.pdf) explains every part with diagrams
and charts.

**Live demo app:** https://olist-lakehouse.streamlit.app (Streamlit Community Cloud, demo mode on a 3,000-order sample)

**Deliverables:** technical documentation [`docs/Final_Report.pdf`](docs/Final_Report.pdf) · presentation on the DEPI template
[`docs/Presentation.pptx`](docs/Presentation.pptx) (extended version: [`docs/Presentation_extended.pptx`](docs/Presentation_extended.pptx))
· Power BI report [`dashboards/olist_report.pbix`](dashboards/olist_report.pbix)

| Sales | Delivery & AI | Daily job |
| --- | --- | --- |
| ![Sales dashboard](docs/screenshots/01_dashboard_sales_top.jpg) | ![Delivery and AI dashboard](docs/screenshots/03_dashboard_delivery_ai_top.jpg) | ![Daily job run](docs/screenshots/07_daily_job_run_graph.jpg) |

## How it works

| Step | What happens | Where |
| --- | --- | --- |
| 1. Ingest | Olist CSVs downloaded with the Kaggle API (history) + a simulator that drops ~300 new orders as JSON every day | `scripts/download_data.py`, `src/ingest/simulate_orders.py`, `scripts/upload_raw.sh` |
| 2. Bronze | Auto Loader copies only new files into tables, unchanged (all text + source file + load time) | `src/pipeline/bronze.py` |
| 3. Silver | Lakeflow declarative pipeline: types, trimming, de-duplication, **expectations**; failing rows go to `quarantine_*` tables | `src/pipeline/silver.py` |
| 4. Gold | Spark SQL builds the star schema (incremental `fact_sales` MERGE), Z-orders it and runs 23 data tests (results in `gold.test_results`) | `src/gold/build_gold.py` |
| 5. Serve | SQL views, analytical queries (window functions, CTEs), Databricks dashboard, Power BI report, SQL alerts, Genie (plain-English questions), [Streamlit app](https://olist-lakehouse.streamlit.app) (free public demo) | `sql/`, `dashboards/` (incl. `olist_report.pbix`), `docs/powerbi_setup.md`, `docs/genie_setup.md`, `app/` |
| 6. Monitor | Row counts / quarantine % per run (`gold.dq_summary`), test results and table freshness on the dashboard's Data health page, job e-mails, 3 SQL alerts, optional daily Slack summary | `src/pipeline/dq_summary.py`, `sql/`, `src/ops/notify_slack.py`, `.github/workflows/daily-summary.yml` |
| 7. Predict | Late-delivery model with Brazilian holiday features (MLflow + Unity Catalog registry), daily scoring of open orders with reasons, weekly drift check (PSI + Evidently report) | `src/ml/` |
| 8. Operate | One Lakeflow Job runs it all daily; Unity Catalog grants; GitHub Actions tests and deploys with Asset Bundles | `databricks.yml`, `resources/`, `.github/workflows/` |

### Azure → free replacements

| Brief (Azure) | This project |
| --- | --- |
| ADLS Gen2 raw / processed / curated | Unity Catalog volume `landing.raw` + schemas `bronze` / `silver` / `gold` |
| Synapse Spark notebooks | Serverless PySpark (Lakeflow pipeline + Python tasks) |
| Synapse serverless SQL, external tables, views | SQL warehouse, views in `gold` |
| Dedicated SQL pool | Gold Delta tables built with Spark SQL (`src/gold/build_gold.py`) |
| Synapse / Data Factory pipelines + monitoring | Lakeflow Jobs (schedule, retries, e-mail alerts) |
| Azure RBAC | Unity Catalog `GRANT`s (`src/setup/01_grants.sql`) |
| Delta Lake + Z-order (optional) | All tables are Delta; `build_gold.py` runs `OPTIMIZE ... ZORDER BY (product_key, store_key)` on `fact_sales` |
| Power BI | Power BI Desktop (free) on the gold tables, plus a Databricks dashboard, Streamlit app and Genie |

## Data model

`fact_sales` (one row per order item) + `dim_date`, `dim_customer` (one row per real person, `customer_unique_id`),
`dim_product`, `dim_store`. **Olist is a marketplace with no shops, so each seller is a "store".**
Revenue = `SUM(gross_amount)` where `gross_amount = price + freight_value`.

## Repository layout

```
databricks.yml                 Asset Bundle (variables, targets)
resources/pipeline.yml         Lakeflow pipeline: bronze + silver
resources/jobs.yml             daily job + weekly model training job (Python tasks run scripts from the volume)
src/setup/                     catalog, schemas, volume, grants (run once)
src/ingest/simulate_orders.py  daily JSON order simulator
src/pipeline/                  bronze.py, silver.py (expectations + quarantine), dq_summary.py
src/gold/build_gold.py         gold star schema (Spark SQL), incremental MERGE, Z-order, 23 data tests
src/ml_job/olist_ml_job.py     src/ml/ bundled into one file for the job (scripts/bundle_ml.py)
src/ml/                        features, br_holidays, modeling, train, score, monitor_drift, local_gold (pandas gold for laptops/CI)
src/ops/notify_slack.py        daily Slack summary
app/                           Streamlit app (demo mode + live Databricks mode)
scripts/                       download_data.py (Kaggle API), upload_raw.sh, upload_code.cmd/.sh, bundle_ml.py
sql/                           views, analysis queries, alert queries
dashboards/README.md           dashboard build sheet
dashboards/olist_report.pbix   Power BI report (Sales, Delivery & AI, Data health) on the gold layer
tests/                         pytest (runs on a 3,000-order sample in tests/fixtures)
.github/workflows/             CI (lint + tests), deploy (on every push to main), daily Slack summary
docs/                          final report, presentations, team roles, architecture + tool stack diagrams, illustrated guide,
                               Power BI and Genie setup, screenshots
```

## Set it up (about 1 hour)

You need: a free [Databricks Free Edition](https://docs.databricks.com/aws/en/getting-started/free-edition) account, a GitHub account,
Python 3.10+, and the [Databricks CLI](https://docs.databricks.com/dev-tools/cli/install.html).

1. **Sign in to the CLI**: `databricks auth login --host https://<your-workspace>.cloud.databricks.com`
2. **Create the catalog, schemas and volume**: open the SQL editor and run `src/setup/00_setup.sql`.
   If your workspace does not allow `CREATE CATALOG`, use the built-in `workspace` catalog instead
   (replace `olist` in the setup SQL, and add `--var="catalog=workspace"` to every bundle command below).
3. **Get and upload the data**: `pip install kaggle && python scripts/download_data.py data/raw` (needs `~/.kaggle/kaggle.json`,
   or download the zip from Kaggle by hand), then `scripts/upload_raw.sh data/raw`
4. **Find your SQL warehouse ID**: SQL Warehouses > your warehouse > Connection details (the last part of the HTTP path).
5. **Upload the job scripts, then deploy** (the Python tasks run their scripts from the volume `landing/raw/code`,
   because Free Edition job machines often fail to read workspace files):
   `scripts\upload_code.cmd olist` (Windows) or `scripts/upload_code.sh` (Mac/Linux), then
   `databricks bundle deploy -t dev --var="warehouse_id=<ID>" --var="notification_email=<you@mail>"`.
   Run the upload again whenever you change a script.
6. **Train the first model** (the daily job's scoring task needs a champion model):
   `databricks bundle run olist_train_model -t dev --var="warehouse_id=<ID>"`
   The first run needs gold tables, so run step 7 once first, then this, then step 7 again.
7. **Run the pipeline**: `databricks bundle run olist_daily -t dev --var="warehouse_id=<ID>"`
8. **Finish in the UI**: run `sql/01_views.sql`, build the dashboard from `dashboards/README.md`,
   create the alerts in `sql/03_alerts.sql`, apply `src/setup/01_grants.sql`, set up Genie with `docs/genie_setup.md`.
   Both job schedules are already on (`pause_status: UNPAUSED` in `resources/jobs.yml`).
   The finished Power BI report is `dashboards/olist_report.pbix` (open it in Power BI Desktop and press Refresh,
   signing in with your own Databricks token); `docs/powerbi_setup.md` explains how it was built.
9. **Publish the app** (optional, free): share.streamlit.io > New app > this repo > `app/streamlit_app.py`. It runs in
   demo mode at once; add the secrets from `app/.streamlit/secrets.toml.example` for live data.

### GitHub Actions secrets

`DATABRICKS_HOST`, `DATABRICKS_TOKEN` (User settings > Developer > Access tokens, scope `all-apis`), `DATABRICKS_WAREHOUSE_ID`,
`NOTIFICATION_EMAIL`, and optionally `SLACK_WEBHOOK_URL` (free Slack incoming webhook). If you use the `workspace`
catalog instead of `olist`, also add the repository **variable** `OLIST_CATALOG=workspace` (Settings > Secrets and
variables > Actions > Variables); the deploy, CI and Slack workflows read it. CI (lint + tests) works without them;
the deploy and the Slack summary need them. The deploy workflow updates the same `dev` deployment you use from your laptop.

## Run it on a laptop (no Databricks needed)

```bash
pip install -r requirements-dev.txt
pytest -q                                           # 20 tests on the bundled sample
streamlit run app/streamlit_app.py                  # the app in demo mode (pip install -r app/requirements.txt)
python src/ml/monitor_drift.py --local-csv /path/to/olist_csvs --reference-end 2018-01-01 --current-start 2018-06-01
python src/ml/train.py --local-csv /path/to/olist_csvs --no-mlflow
python src/ingest/simulate_orders.py --raw-dir <folder with table sub-folders> --out-dir /tmp/sim --orders 50
```

`src/ml/local_gold.py` builds the gold tables in pandas from the CSVs, which lets the BI and AI people work
before the real gold tables exist.

## What the data shows (computed from the full dataset)

- 99,441 orders (Sep 2016 to Oct 2018), 96,096 real customers, 3,095 sellers, 15.84M BRL revenue.
- **8.1%** of delivered orders arrive late; late orders average **2.57** review stars vs **4.29** on time.
- Lateness comes in waves: 14.3% in Nov 2017 (Black Friday), 16–21% in Feb–Mar 2018.
- Quality issues the pipeline handles: 1,000,163 geolocation rows → 19,015 zip prefixes (261,831 exact duplicates),
  814 repeated review ids, 610 products without a category, 2,965 orders never delivered.

## AI model: late-delivery risk

- **Label**: delivered after the promised date. **Unit**: one order.
- **Features**: promised days, customer–seller distance, freight/price, size and weight, states, main category,
  payment, seller's past late rate, orders in the previous 7 days, late share of deliveries completed in the
  previous 30 days (network and customer state), and Brazilian holidays (national holidays before the promised date,
  days to the next holiday, Black Friday window). Every feature uses only information known at purchase time.
- **Validation**: split by time (train < Apr 2018, validate Apr–May 2018, test Jun–Aug 2018), never shuffled.
- **Candidates**: logistic regression and gradient boosting; the winner is chosen on the validation window.
- **Result on the unseen test months** (local run on the full dataset): logistic regression wins.
  ROC-AUC **0.71**; the riskiest 10% of orders contain **23%** of the late deliveries (2.3× better than random).
  The holiday features added a small gain (top-10% recall 22.0% → 22.8%).
  Boosted trees overfit the 2018 waves (test ROC-AUC 0.52), which is why the selection step matters.
- **Output**: `gold.order_delivery_risk` with `risk_score`, `risk_band` (low/medium/high) and the top 3 reasons.
  Scores are ranking scores (the model is trained with balanced class weights), not calibrated probabilities.
- **Drift monitoring**: every week `monitor_drift.py` compares recent orders with the year before using PSI per
  feature (and an Evidently HTML report saved to `/Volumes/olist/landing/raw/reports/`), writing `gold.model_drift`.
  On the real data it flags `promised_days` (Olist promised faster deliveries in 2018), a reason to retrain.
- Honest limit: lateness here is driven a lot by events outside the data (strikes, peak seasons), so expect a
  useful ranking, not precise predictions. Retrain weekly with the `olist_train_model` job.

## Team 228

| Member | Role | Owns |
| --- | --- | --- |
| Hussain Kamel Refat Zaid (Team Leader) | Lead + platform | workspace, Unity Catalog, GitHub, CI/CD, jobs, Slack (`databricks.yml`, `resources/`, `.github/`, `scripts/`, `src/ops/`) |
| Mazen Ahmed Ahmed Elnaghy | Ingestion | upload, Auto Loader, simulator (`src/ingest/`, `src/pipeline/bronze.py`) |
| Aya Khaled Hamed Saleh | Silver + quality | pipeline, expectations, quarantine, run summary (`src/pipeline/silver.py`, `dq_summary.py`) |
| AbdulMoneim Yasser AbdulMoneim Badr | Gold | star schema, MERGE, Z-order, data tests (`src/gold/build_gold.py`) |
| Alaa Ebaid Abdelaziz Ahmed | BI + SQL | views, queries, dashboard, Power BI, alerts, Genie, Streamlit app (`sql/`, `dashboards/`, `docs/powerbi_setup.md`, `app/`) |
| Ahmed Khaled Abdelsattar Gebreel | AI model | features, holidays, training, scoring, drift (`src/ml/`) |

Who presents what, and how each member prepares: [`docs/team/Team228_Roles.pdf`](docs/team/Team228_Roles.pdf),
[`docs/team/Team228_Study_and_Tasks.pdf`](docs/team/Team228_Study_and_Tasks.pdf).
Day 1 contracts (silver columns in `src/pipeline/silver.py`, gold columns in `src/gold/build_gold.py`) let all six work
in parallel; the day-by-day schedule is on pages 10–11 of the guide.

## Notes and known limits

- Everything runs on Databricks Free Edition with serverless compute: the daily job (5 tasks), the pipeline,
  model training, the dashboard and the alerts. The Python logic (simulator, features, holidays, model, drift,
  app data, Slack message) is also tested with `pytest` in CI.
- Why no dbt: on Free Edition the job machines intermittently fail to read multi-file projects from workspace
  files (the dbt task failed while copying the project), so the gold layer is one Spark SQL script run from the
  Unity Catalog volume. It builds the same star schema and runs the same kind of tests (keys unique and not null,
  relationships, value ranges, accepted values).
- Free Edition limits: one 2X-Small SQL warehouse, up to 5 concurrent job tasks, serverless only, and inactive
  accounts may be deleted, so keep everything in this repo.
- `fact_sales` loads incrementally (merge on `order_id, order_item_id`); a review or payment that arrives later than its
  order is picked up by the weekly full rebuild (first task of `olist_train_model`, `build_gold.py --full-refresh`).
- Only orders bought in the 45 days before the newest order are scored as open (`OPEN_ORDER_MAX_AGE_DAYS` in
  `src/ml/features.py`), so the 2,965 historical orders that were never delivered and old simulated orders that never
  close do not pile up in `gold.order_delivery_risk`.
- Rows that break a silver rule go to `quarantine_*` even when the rule evaluates to NULL (for example a missing status).

## Data licence

Olist dataset by Olist and André Sionek, published on Kaggle under CC BY-NC-SA 4.0. The 3,000-order sample in
`tests/fixtures/` is a subset of it, used for tests only.
