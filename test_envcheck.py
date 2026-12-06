import json
import pytest
from envcheck import lint, parse, main


def codes(issues): return {c for _, _, c, _, _ in issues}
def keys(issues): return {k for _, _, _, k, _ in issues if k}

BASE = "A=1\nB=\"two words\"\nC=plain\n"


def test_clean_file_has_no_issues():
    assert lint(BASE) == []


def test_parse_returns_keys_in_order():
    entries, issues = parse("A=1\n# note\n\nB=2\n")
    assert entries == [(1, "A"), (4, "B")] and issues == []


def test_duplicate_key_is_an_error():
    issues = lint("A=1\nA=2\n")
    assert ("error", "duplicate-key") in {(lv, c) for _, lv, c, _, _ in issues}


def test_duplicate_message_points_at_first_line():
    issues = lint("A=1\nA=2\n")
    msg = [m for _, _, c, _, m in issues if c == "duplicate-key"][0]
    assert "line 1" in msg


def test_unquoted_spaces_warn():
    assert "unquoted-spaces" in codes(lint("C=unquoted value\n"))


def test_quoted_value_with_spaces_is_fine():
    assert lint("B=\"two words\"\n") == []
    assert lint("B='two words'\n") == []


def test_inline_hash_is_noted():
    assert "inline-hash" in codes(lint("D=abc#def\n"))


def test_empty_value_is_noted():
    assert "empty-value" in codes(lint("E=\n"))


def test_export_prefix_is_accepted():
    assert lint("export F=1\n") == []


def test_comment_and_blank_lines_skipped():
    assert lint("# just a comment\n\n   \n") == []


def test_missing_equals_is_an_error():
    assert "not-assignment" in codes(lint("JUSTAWORD\n"))


def test_empty_key_is_an_error():
    assert "empty-key" in codes(lint("=value\n"))


def test_odd_key_warns():
    assert "odd-key" in codes(lint("BAD KEY=1\n"))


def test_trailing_whitespace_noted():
    assert "trailing-whitespace" in codes(lint("G=1 \n"))


def test_unbalanced_quote_warns():
    assert "unbalanced-quote" in codes(lint('H="abc\n'))
    assert "unbalanced-quote" in codes(lint('I=abc"\n'))


def test_value_containing_equals_sign_is_kept():
    entries, issues = parse("TOKEN=abc==\n")
    assert entries == [(1, "TOKEN")] and issues == []


# --- comparison against an example file ---

def test_missing_key_is_an_error():
    issues = lint("A=1\n", "A=1\nB=2\n")
    assert ("error", "missing-key") in {(lv, c) for _, lv, c, _, _ in issues}
    assert "B" in keys(issues)


def test_undocumented_key_is_noted():
    issues = lint("A=1\nZ=9\n", "A=1\n")
    assert "undocumented-key" in codes(issues) and "Z" in keys(issues)


def test_identical_files_have_no_issues():
    assert lint(BASE, BASE) == []


def test_missing_key_message_names_example_line():
    issues = lint("A=1\n", "A=1\nB=2\n")
    msg = [m for _, _, c, _, m in issues if c == "missing-key"][0]
    assert "line 2" in msg


# --- adversarial / string-edge regression tests ---

@pytest.mark.parametrize("text", ["", "\n\n", "\x00\x01\x02", "=" * 500, "A" * 50000 + "=1",
                                  "\ufeff", "\r", "A=1\r\nB=2\r\n", "\u202eX=1", "KEY=\U0001F600"])
def test_hostile_input_never_raises(text):
    issues = lint(text)
    assert isinstance(issues, list)
    assert all(len(i) == 5 for i in issues)


def test_bom_does_not_break_the_first_key():
    assert lint("\ufeffA=1\n") == []


def test_crlf_is_not_reported_as_trailing_whitespace():
    assert lint("A=1\r\nB=2\r\n") == []


def test_huge_file():
    text = "".join(f"KEY_{i}=v\n" for i in range(20000))
    assert lint(text) == []


def test_arabic_and_unicode_keys_and_values():
    issues = lint("مفتاح=قيمة\n")
    assert "odd-key" in codes(issues)   # non-ascii key, flagged but not fatal


def test_lint_rejects_non_string():
    with pytest.raises(TypeError):
        lint(None)
    with pytest.raises(TypeError):
        lint("A=1", example_text=5)


def test_values_are_never_printed(tmp_path, capsys):
    p = tmp_path / ".env"
    p.write_text("SECRET=super-secret-value\nSECRET=other-secret-value\n", encoding="utf-8")
    main([str(p)])
    out = capsys.readouterr().out
    assert "SECRET" in out and "super-secret-value" not in out and "other-secret-value" not in out


def test_values_are_never_printed_in_json(tmp_path, capsys):
    p = tmp_path / ".env"
    p.write_text("TOKEN=abc123secret\n", encoding="utf-8")
    main([str(p), "--json"])
    out = capsys.readouterr().out
    json.loads(out)
    assert "abc123secret" not in out


def test_main_missing_file_is_clean(tmp_path, capsys):
    rc = main([str(tmp_path / "nope.env")])
    err = capsys.readouterr().err
    assert rc == 2 and "no such file" in err and "Traceback" not in err


def test_main_directory_is_clean(tmp_path, capsys):
    rc = main([str(tmp_path)])
    err = capsys.readouterr().err
    assert rc == 2 and "is a directory" in err and "Traceback" not in err


def test_main_invalid_utf8_is_clean(tmp_path, capsys):
    p = tmp_path / "bad.env"
    p.write_bytes(b"CAF\xe9=1\n")
    rc = main([str(p)])
    err = capsys.readouterr().err
    assert rc == 2 and "UTF-8" in err and "Traceback" not in err


def test_main_bom_file(tmp_path, capsys):
    p = tmp_path / ".env"
    p.write_bytes(b"\xef\xbb\xbfA=1\n")
    assert main([str(p)]) == 0
    assert "0 error(s)" in capsys.readouterr().out


class _FakeStdin:
    def __init__(self, data): self.buffer = __import__("io").BytesIO(data)


def test_main_stdin_bytes(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", _FakeStdin(b"A=1\nA=2\n"))
    assert main([]) == 1
    assert "duplicate-key" in capsys.readouterr().out


def test_main_stdin_text_stream(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("A=1\n"))
    assert main([]) == 0
    assert "0 error(s)" in capsys.readouterr().out


def test_main_exit_codes(tmp_path, capsys):
    good = tmp_path / "good.env"; good.write_text("A=1\n")
    warn = tmp_path / "warn.env"; warn.write_text("A=unquoted value\n")
    bad = tmp_path / "bad.env"; bad.write_text("A=1\nA=2\n")
    assert main([str(good)]) == 0
    assert main([str(warn)]) == 0     # warnings alone do not fail
    assert main([str(bad)]) == 1


def test_main_json_shape(tmp_path, capsys):
    p = tmp_path / ".env"; p.write_text("A=1\nA=2\n", encoding="utf-8")
    main([str(p), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert set(data) == {"ok", "counts", "issues"}
    assert data["ok"] is False and data["counts"]["error"] == 1
    assert set(data["issues"][0]) == {"line", "level", "code", "key", "message"}


def test_main_example_comparison(tmp_path, capsys):
    env = tmp_path / ".env"; env.write_text("A=1\n")
    ex = tmp_path / ".env.example"; ex.write_text("A=1\nB=2\n")
    assert main([str(env), "--example", str(ex)]) == 1
    out = capsys.readouterr().out
    assert "missing-key B" in out


def test_main_missing_example_is_clean(tmp_path, capsys):
    env = tmp_path / ".env"; env.write_text("A=1\n")
    assert main([str(env), "--example", str(tmp_path / "nope")]) == 2
    assert "no such file" in capsys.readouterr().err
