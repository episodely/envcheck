"""Lint .env files and compare them with .env.example.

Values are never printed, so the output is safe to paste into a bug report.
"""
import os, re, sys, argparse, json

KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-]*$")
ASSIGN = re.compile(r"^([^=]*?)\s*=\s*(.*)$")
QUOTES = "\"'"
EXAMPLE_NAMES = (".env.example", ".env.sample", ".env.template")


def find_example(path):
    """Return a sibling example file for path, or None. Used when --example is not given."""
    if not path:
        return None
    try:
        here = os.path.abspath(path)
    except (TypeError, ValueError):
        return None
    folder = os.path.dirname(here)
    for name in EXAMPLE_NAMES:
        candidate = os.path.join(folder, name)
        if os.path.abspath(candidate) == here:
            continue
        if os.path.isfile(candidate):
            return candidate
    return None


def _issues_for_value(key, val):
    """Problems with one value. Returns (level, code, message) tuples; never echoes val."""
    out = []
    if val == "":
        return [("info", "empty-value", "Key is set to an empty string.")]
    if val != val.rstrip():
        out.append(("info", "trailing-whitespace", "Value has trailing whitespace; many parsers keep it."))
    starts, ends = val[0] in QUOTES, val[-1] in QUOTES
    if starts and ends and len(val) >= 2:
        inner = val[1:-1]
        if val[0] in inner:
            out.append(("info", "escaped-quote", "Quoted value contains its own quote character; check the escaping."))
        return out
    if starts != ends:
        out.append(("warn", "unbalanced-quote", "Value starts or ends with a quote character but not both."))
        return out
    body = val.strip()
    if re.search(r"\s", body):
        out.append(("warn", "unquoted-spaces", "Unquoted value contains spaces; quote it or the value gets cut short."))
    if "#" in body:
        out.append(("info", "inline-hash", "Unquoted value contains '#': some parsers keep it, some treat it as a comment."))
    return out


def parse(text):
    """Parse .env text into ordered (line_no, key) entries plus syntax issues."""
    entries, issues = [], []
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # keep trailing whitespace on the value: parsers disagree about it, and it is invisible
        body = raw.lstrip()
        if body.startswith("export "):
            body = body[7:].lstrip()
        m = ASSIGN.match(body)
        if not m:
            issues.append((no, "error", "not-assignment", "", "Line is not KEY=VALUE; quote values that contain spaces or #."))
            continue
        key = m.group(1).strip()
        val = m.group(2)
        if not key:
            issues.append((no, "error", "empty-key", "", "Line has no key before '='."))
            continue
        if not KEY_RE.match(key):
            issues.append((no, "warn", "odd-key", key, "Key has characters some parsers reject; use letters, digits, _ . -"))
        entries.append((no, key))
        for level, code, message in _issues_for_value(key, val):
            issues.append((no, level, code, key, message))
    return entries, issues


def lint(text, example_text=None):
    """Lint one .env body, optionally against an example file. Returns a sorted issue list."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if example_text is not None and not isinstance(example_text, str):
        raise TypeError("example_text must be a string")
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    entries, issues = parse(text)
    first = {}
    for no, key in entries:
        if key in first:
            issues.append((no, "error", "duplicate-key", key, f"Key is also set on line {first[key]}; the last one wins."))
        else:
            first[key] = no
    if example_text is not None:
        example_text = example_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        ex_entries, _ = parse(example_text)
        ex_line, ex_keys = {}, []
        for no, key in ex_entries:
            if key not in ex_line:
                ex_line[key] = no
                ex_keys.append(key)
        for key in ex_keys:
            if key not in first:
                issues.append((0, "error", "missing-key", key, f"Set in the example (line {ex_line[key]}) but missing here; startup usually needs it."))
        for key in first:
            if key not in ex_line:
                issues.append((first[key], "info", "undocumented-key", key, "Not in the example; add it there so new setups know about it."))
    issues.sort(key=lambda i: (i[0], i[1] != "error", i[2], i[3]))
    return issues


def read_input(path):
    """Read a file (or stdin) as UTF-8 text, or raise ValueError with a printable message."""
    if path is None:
        stream = getattr(sys.stdin, "buffer", None)
        if stream is None:          # already a text stream (tests, some runners)
            return sys.stdin.read()
        data, label = stream.read(), "stdin"
    else:
        label = path
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except FileNotFoundError:
            raise ValueError(f"no such file: {path}")
        except IsADirectoryError:
            raise ValueError(f"is a directory: {path}")
        except PermissionError:
            raise ValueError(f"permission denied: {path}")
        except OSError as exc:
            raise ValueError(f"could not read {path}: {exc.strerror or exc}")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label} is not valid UTF-8 (byte {exc.start}); convert it to UTF-8 first")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="envcheck", description="Lint a .env file, optionally against .env.example. Values are never printed.")
    ap.add_argument("file", nargs="?", help="the .env file (default: stdin)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--example", metavar="PATH", help="compare against this example file")
    g.add_argument("--no-example", action="store_true", help="do not look for a sibling .env.example")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    example_path = a.example
    auto_example = False
    if not example_path and not a.no_example:
        example_path = find_example(a.file)
        auto_example = example_path is not None
    try:
        text = read_input(a.file)
        example = read_input(example_path) if example_path else None
    except ValueError as exc:
        print(f"envcheck: {exc}", file=sys.stderr)
        return 2
    issues = lint(text, example)
    counts = {lv: sum(1 for i in issues if i[1] == lv) for lv in ("error", "warn", "info")}
    try:
        if a.json:
            print(json.dumps({
                "ok": counts["error"] == 0,
                "counts": counts,
                "example": example_path,
                "issues": [dict(line=n, level=lv, code=c, key=k, message=m) for n, lv, c, k, m in issues],
            }, indent=2))
        else:
            for n, lv, c, k, m in issues:
                where = f"{n:>4}" if n else "   -"
                print(f"{where} [{lv}] {c}{' ' + k if k else ''}: {m}")
            if auto_example:
                print(f"compared with {example_path}")
            print(f"{counts['error']} error(s), {counts['warn']} warning(s), {counts['info']} note(s).")
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except BrokenPipeError:
            pass
        return 0
    return 1 if counts["error"] else 0


if __name__ == "__main__":
    sys.exit(main())
