import importlib.util

from app.config import PROJECT_ROOT
from app.finance.seed import DEFAULT_CATEGORIES, DEFAULT_SETTINGS


def _migration():
    path = PROJECT_ROOT / "alembic" / "versions" / "0002_sprint1_finance.py"
    spec = importlib.util.spec_from_file_location("m0002", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migrasi_dan_seed_sama():
    m = _migration()
    assert m.CATEGORIES == DEFAULT_CATEGORIES
    assert m.SETTINGS == DEFAULT_SETTINGS


def test_angka_handoff():
    total = sum(b for _, b, _, _ in DEFAULT_CATEGORIES)
    flex = sum(b for _, b, _, daily in DEFAULT_CATEGORIES if daily)
    assert total == 5_729_000
    assert flex == 2_110_000
    excluded = {n for n, _, _, daily in DEFAULT_CATEGORIES if not daily}
    assert excluded == {"Kos & Tempat Tinggal", "Tabungan", "Cadangan", "Listrik"}
