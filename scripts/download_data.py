"""Download the Olist dataset with the Kaggle API (free).

One-time setup: kaggle.com > Settings > API > Create New Token, save kaggle.json to ~/.kaggle/kaggle.json
Then:  pip install kaggle && python scripts/download_data.py data/raw
Next:  scripts/upload_raw.sh data/raw          (puts the CSVs into the Databricks landing volume)
"""
import sys
from pathlib import Path

DATASET = "olistbr/brazilian-ecommerce"
EXPECTED = 9


def main(dest: str = "data/raw") -> None:
    from kaggle.api.kaggle_api_extended import KaggleApi

    out = Path(dest)
    out.mkdir(parents=True, exist_ok=True)
    api = KaggleApi()
    api.authenticate()
    api.dataset_download_files(DATASET, path=str(out), unzip=True, quiet=False)
    files = sorted(p.name for p in out.glob("*.csv"))
    print(f"{len(files)} CSV files in {out}:", *files, sep="\n  ")
    if len(files) < EXPECTED:
        sys.exit(f"expected {EXPECTED} CSV files, found {len(files)}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
