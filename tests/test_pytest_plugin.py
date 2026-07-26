def test_marker_fails_test_over_budget(pytester):
    pytester.makepyfile(
        """
        import sqlite3, pytest
        from telemetry_checker.adapters.dbapi import instrument_connection

        @pytest.mark.query_budget(max=10, nplusone=2)
        def test_nplusone():
            conn = instrument_connection(sqlite3.connect(":memory:"))
            conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
            conn.executemany("INSERT INTO users (id) VALUES (?)",
                             [(i,) for i in range(1, 51)])
            ids = [r[0] for r in conn.execute("SELECT id FROM users").fetchall()]
            for uid in ids:
                conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        """
    )
    result = pytester.runpytest()
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*N+1*"])


def test_marker_passes_under_budget(pytester):
    pytester.makepyfile(
        """
        import sqlite3, pytest
        from telemetry_checker.adapters.dbapi import instrument_connection

        @pytest.mark.query_budget(max=10)
        def test_ok():
            conn = instrument_connection(sqlite3.connect(":memory:"))
            conn.execute("CREATE TABLE t (id INTEGER)")
            conn.execute("SELECT * FROM t")
        """
    )
    result = pytester.runpytest()
    result.assert_outcomes(passed=1)


def test_assert_max_queries_fixture_fails_when_exceeded(pytester):
    pytester.makepyfile(
        """
        import sqlite3
        from telemetry_checker.adapters.dbapi import instrument_connection

        def test_cm(assert_max_queries):
            conn = instrument_connection(sqlite3.connect(":memory:"))
            conn.execute("CREATE TABLE t (id INTEGER)")
            with assert_max_queries(2):
                conn.execute("INSERT INTO t VALUES (1)")
                conn.execute("INSERT INTO t VALUES (2)")
                conn.execute("INSERT INTO t VALUES (3)")
        """
    )
    result = pytester.runpytest()
    result.assert_outcomes(failed=1)
