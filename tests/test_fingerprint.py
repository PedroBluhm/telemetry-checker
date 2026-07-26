from telemetry_checker.core.fingerprint import fingerprint, normalize


def test_normalize_replaces_numeric_literal_so_shape_is_stable():
    a = normalize("SELECT * FROM users WHERE id = 1")
    b = normalize("SELECT * FROM users WHERE id = 2")
    assert a == b
    assert a == "select * from users where id = ?"


def test_normalize_replaces_string_literal():
    a = normalize("SELECT * FROM users WHERE name = 'alice'")
    b = normalize("SELECT * FROM users WHERE name = 'bob'")
    assert a == b
    assert a == "select * from users where name = ?"


def test_normalize_handles_escaped_quote_inside_string():
    a = normalize("SELECT * FROM t WHERE s = 'o''brien'")
    assert a == "select * from t where s = ?"


def test_normalize_unifies_param_placeholders():
    qmark = normalize("SELECT * FROM users WHERE id = ?")
    pyformat = normalize("SELECT * FROM users WHERE id = %s")
    named = normalize("SELECT * FROM users WHERE id = :id")
    numbered = normalize("SELECT * FROM users WHERE id = $1")
    assert qmark == pyformat == named == numbered == "select * from users where id = ?"


def test_normalize_collapses_in_list_regardless_of_length():
    a = normalize("SELECT * FROM users WHERE id IN (1, 2, 3)")
    b = normalize("SELECT * FROM users WHERE id IN (7, 8)")
    assert a == b
    assert a == "select * from users where id in (?)"


def test_normalize_strips_line_and_block_comments():
    sql = "SELECT id /* pick */ FROM users -- trailing\nWHERE id = 1"
    assert normalize(sql) == "select id from users where id = ?"


def test_normalize_does_not_touch_digits_inside_identifiers():
    assert normalize("SELECT * FROM oauth2_clients") == "select * from oauth2_clients"


def test_fingerprint_is_stable_hash_of_normalized_form():
    a = fingerprint("SELECT * FROM users WHERE id = 1")
    b = fingerprint("SELECT * FROM users WHERE id = 999")
    assert a == b
    assert isinstance(a, str) and len(a) == 16
