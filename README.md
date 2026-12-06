# envcheck

Lint a `.env` file and diff it against `.env.example`. Catches the mistakes that break a deploy or quietly leak: duplicate keys, keys missing from the example, keys set locally that nobody documented, unquoted values with spaces, broken quotes, stray whitespace and empty values.

Values are **never printed**. The output names keys and line numbers only, so it is safe to paste into a bug report or CI log. Pure Python, no dependencies, runs offline.

```
$ python envcheck.py .env --example .env.example
   - [error] missing-key REDIS_URL: Set in the example (line 3) but missing here; startup usually needs it.
   2 [error] duplicate-key DATABASE_URL: Key is also set on line 1; the last one wins.
   3 [warn] unquoted-spaces APP_NAME: Unquoted value contains spaces; quote it or the value gets cut short.
   4 [info] undocumented-key DEBUG_MODE: Not in the example; add it there so new setups know about it.
2 error(s), 1 warning(s), 1 note(s).
```

## Install

```
pip install episodely-envcheck
```

Or copy `envcheck.py` into your project, it has no dependencies.

## Usage

```
python envcheck.py .env                          # lint one file
python envcheck.py .env --example .env.example   # also compare keys
cat .env | python envcheck.py                    # read stdin
python envcheck.py .env --example .env.example --json
```

Exit code is 1 when there is at least one `error`, so it fits CI. Warnings and notes alone exit 0. `--json` gives `{ok, counts, issues}` for tooling.

## Checks

| Code | Level | Meaning |
|---|---|---|
| `duplicate-key` | error | the same key is set twice; the last one silently wins |
| `missing-key` | error | the example file sets it, this file does not |
| `not-assignment` | error | a line that is not `KEY=VALUE` (usually a value with spaces or `#`) |
| `empty-key` | error | a line with `=` but no key |
| `odd-key` | warn | key characters some parsers reject |
| `unbalanced-quote` | warn | value starts or ends with a quote but not both |
| `unquoted-spaces` | warn | unquoted value contains spaces |
| `inline-hash` | info | unquoted value contains `#`; parsers disagree |
| `trailing-whitespace` | info | value ends in spaces or tabs, which some parsers keep |
| `empty-value` | info | key is set to an empty string |
| `escaped-quote` | info | quoted value contains its own quote character |
| `undocumented-key` | info | set here but not in the example |

`export KEY=VALUE` is accepted, `#` comment lines and blank lines are skipped, and a UTF-8 BOM or CRLF line endings are handled. A missing file, a directory or non-UTF-8 input exits 2 with one line on stderr, never a traceback.

## Test

```
python -m pytest
```

MIT licensed.
