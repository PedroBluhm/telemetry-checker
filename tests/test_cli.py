import io
import json
import sys

from telemetry_checker.cli import _emit, run_cli

_MODULE_SRC = '''
import sqlite3
from telemetry_checker.adapters.dbapi import instrument_connection
from telemetry_checker.harness import DatabaseProvider, Scenario


class SqliteProvider(DatabaseProvider):
    def setup(self):
        conn = instrument_connection(sqlite3.connect(":memory:"))
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
        conn.executemany("INSERT INTO users (id) VALUES (?)", [(i,) for i in range(1, 51)])
        return conn

    def teardown(self, handle):
        handle.close()


def naive(conn):
    ids = [r[0] for r in conn.execute("SELECT id FROM users").fetchall()]
    for uid in ids:
        conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def optimized(conn):
    conn.execute("SELECT * FROM users").fetchall()


def naive_spec():
    return [Scenario("list-users-naive", naive)], SqliteProvider()


def good_spec():
    return [Scenario("list-users-optimized", optimized)], SqliteProvider()
'''


def _write_module(tmp_path, monkeypatch, name):
    (tmp_path / f"{name}.py").write_text(_MODULE_SRC, encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    sys.modules.pop(name, None)
    return name


def test_run_returns_nonzero_and_json_when_gate_fails(tmp_path, monkeypatch, capsys):
    mod = _write_module(tmp_path, monkeypatch, "scen_fail")
    code = run_cli(["run", "--scenarios", f"{mod}:naive_spec", "--format", "json",
                    "--max-queries", "10"])
    out = capsys.readouterr().out
    assert code == 1
    doc = json.loads(out)
    assert doc["passed"] is False
    assert doc["scenarios"][0]["name"] == "list-users-naive"


def test_run_returns_zero_when_optimized(tmp_path, monkeypatch, capsys):
    mod = _write_module(tmp_path, monkeypatch, "scen_ok")
    code = run_cli(["run", "--scenarios", f"{mod}:good_spec", "--format", "json",
                    "--max-queries", "10"])
    assert code == 0
    assert json.loads(capsys.readouterr().out)["passed"] is True


def test_run_writes_sarif_to_out_file(tmp_path, monkeypatch):
    mod = _write_module(tmp_path, monkeypatch, "scen_sarif")
    out_file = tmp_path / "results.sarif"
    code = run_cli(["run", "--scenarios", f"{mod}:naive_spec", "--format", "sarif",
                    "--out", str(out_file), "--max-queries", "10"])
    assert code == 1
    doc = json.loads(out_file.read_text(encoding="utf-8"))
    assert doc["version"] == "2.1.0"
    assert any(r["ruleId"] == "TC-NPLUSONE" for r in doc["runs"][0]["results"])


def test_report_rerenders_json_finding_to_markdown(tmp_path, monkeypatch, capsys):
    mod = _write_module(tmp_path, monkeypatch, "scen_report")
    finding = tmp_path / "finding.json"
    run_cli(["run", "--scenarios", f"{mod}:naive_spec", "--format", "json",
             "--out", str(finding), "--max-queries", "10"])
    code = run_cli(["report", str(finding), "--format", "markdown"])
    out = capsys.readouterr().out
    assert code == 1
    assert "REPROVOU" in out
    assert "list-users-naive" in out


def test_emit_falls_back_to_utf8_on_legacy_console(monkeypatch):
    class Cp1252Stdout:
        def __init__(self):
            self.buffer = io.BytesIO()

        def write(self, s):
            s.encode("cp1252")  # levanta UnicodeEncodeError em emojis

        def flush(self):
            pass

    fake = Cp1252Stdout()
    monkeypatch.setattr(sys, "stdout", fake)
    _emit("status ❌ REPROVOU", None)
    assert "❌" in fake.buffer.getvalue().decode("utf-8")
