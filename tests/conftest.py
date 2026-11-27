import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "ml"))
sys.path.insert(0, str(ROOT / "src" / "ingest"))
SAMPLE = ROOT / "tests" / "fixtures" / "olist_sample"


@pytest.fixture(scope="session")
def sample_dir() -> Path:
    return SAMPLE


@pytest.fixture(scope="session")
def gold(sample_dir):
    from local_gold import load_gold
    return load_gold(sample_dir)


@pytest.fixture()
def landing(tmp_path, sample_dir):
    """The sample CSVs arranged like the landing volume: <table>/<file>.csv"""
    layout = {"customers": "olist_customers_dataset.csv", "products": "olist_products_dataset.csv",
              "sellers": "olist_sellers_dataset.csv", "order_items": "olist_order_items_dataset.csv"}
    for folder, f in layout.items():
        (tmp_path / "raw" / folder).mkdir(parents=True)
        shutil.copy(sample_dir / f, tmp_path / "raw" / folder / f)
    return tmp_path
