"""Custom storage_dir must carry the database and logs with it."""

from aegis_core.config import Settings


def test_paths_derive_from_custom_storage_dir(tmp_path):
    s = Settings(storage_dir=tmp_path / "data", _env_file=None)
    assert s.db_path == tmp_path / "data" / "aegis.db"
    assert s.logs_dir == tmp_path / "data" / "logs"


def test_explicit_paths_win(tmp_path):
    s = Settings(storage_dir=tmp_path / "data",
                 db_path=tmp_path / "elsewhere.db", _env_file=None)
    assert s.db_path == tmp_path / "elsewhere.db"
    assert s.logs_dir == tmp_path / "data" / "logs"
