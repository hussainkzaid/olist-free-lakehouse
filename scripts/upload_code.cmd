@echo off
rem Copies the job scripts to the Unity Catalog volume the jobs run them from.
rem Usage (from the project folder):  scripts\upload_code.cmd [profile] [catalog]
rem Run it before every "databricks bundle deploy".
setlocal
set PROFILE=%1
if "%PROFILE%"=="" set PROFILE=olist
set CAT=%2
if "%CAT%"=="" set CAT=olist
set DEST=dbfs:/Volumes/%CAT%/landing/raw/code

where python >nul 2>nul && python scripts\bundle_ml.py
databricks fs mkdir %DEST% --profile %PROFILE% || exit /b 1
for %%F in (src\ingest\simulate_orders.py src\gold\build_gold.py src\pipeline\dq_summary.py src\ml_job\olist_ml_job.py) do (
  databricks fs cp --overwrite %%F %DEST%/%%~nxF --profile %PROFILE% || exit /b 1
)
databricks fs ls %DEST% --profile %PROFILE%
echo Code uploaded to %DEST%
