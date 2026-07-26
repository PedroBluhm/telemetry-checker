from telemetry_checker.config import load_config


def test_load_config_from_pyproject(tmp_path):
    p = tmp_path / "pyproject.toml"
    p.write_text(
        "[tool.telemetry_checker]\n"
        "max_queries = 5\n"
        "nplusone_min_repeats = 3\n"
        'fail_on = "count"\n'
        'ignore = ["django_migrations"]\n',
        encoding="utf-8",
    )
    cfg = load_config(p)
    assert cfg.max_queries == 5
    assert cfg.nplusone_min_repeats == 3
    assert cfg.fail_on == "count"
    assert "django_migrations" in cfg.ignore


def test_load_config_defaults_when_file_missing(tmp_path):
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg.max_queries == 10
    assert cfg.nplusone_min_repeats == 2
    assert cfg.fail_on == "both"


def test_env_overrides_file_and_defaults(monkeypatch):
    monkeypatch.setenv("TELEMETRY_CHECKER_MAX_QUERIES", "7")
    monkeypatch.setenv("TELEMETRY_CHECKER_IGNORE", "a,b")
    cfg = load_config(None)
    assert cfg.max_queries == 7
    assert cfg.ignore == ("a", "b")


def test_explicit_overrides_win(tmp_path):
    cfg = load_config(None, max_queries=3)
    assert cfg.max_queries == 3
