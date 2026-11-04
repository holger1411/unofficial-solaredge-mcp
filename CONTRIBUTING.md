# Contributing

Thanks for your interest in improving this project! Contributions of all kinds
are welcome — bug reports, fixes, new tools, and documentation.

## Development setup

```bash
git clone https://github.com/holger1411/unofficial-solaredge-mcp.git
cd unofficial-solaredge-mcp
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Running the tests

```bash
.venv/bin/pytest
```

All tests use a mocked HTTP layer (`respx`) and require **no** real SolarEdge
credentials or network access. Please keep it that way — never add tests that
call the live API (it would consume the daily request budget and leak secrets).

## Guidelines

- **Follow TDD:** write a failing test first, then the implementation.
- **Keep the layering:** all HTTP knowledge lives in `client.py`; tools are pure
  functions that take a client and return `(data, api_call_count)`.
- **Never log or commit secrets.** Client secrets, access and refresh tokens must never appear in logs, cache
  keys, error messages, tests, or fixtures.
- **English** for code, comments, docs, and commit messages.
- Run `pytest` and make sure everything is green before opening a PR.

## Pull requests

1. Fork the repo and create a feature branch.
2. Make your change with accompanying tests.
3. Ensure `pytest` passes.
4. Open a PR describing the change and the motivation.
