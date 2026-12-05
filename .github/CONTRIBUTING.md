<!--
SPDX-FileCopyrightText: 2025-2026 Andrey Kotlyar <guitar0.app@gmail.com>

SPDX-License-Identifier: AGPL-3.0-or-later
-->

# Contributing to the Guitar0 backend

Django + DRF REST API for a guitar education platform. Python, PDM, pytest.

> Start with the [organization contributing guide](https://github.com/guitar0-net/.github/blob/main/CONTRIBUTING.md): it covers issues, branches,
> commits, pull requests, and licensing of contributions. This file covers only what is specific to this repository.

## Getting Started

```bash
# Install dependencies
pdm install
pdm run pre-commit install

# Copy and fill in env vars (edit the file after copying)
cp .env.example .env.development

# Apply migrations and start the dev server
make run
```

`make run` runs pending migrations and starts the development server.

Or with Docker (no env setup needed):

```bash
docker compose up
```

Before opening a PR, make sure the tests pass:

```bash
make test
```

## Branches and commits

Besides the [shared branch prefixes](https://github.com/guitar0-net/.github/blob/main/CONTRIBUTING.md#branch-names), `deploy/` and `docker/` also get the `infrastructure` label.

Commit messages follow the [shared convention](https://github.com/guitar0-net/.github/blob/main/CONTRIBUTING.md#commit-messages) and are checked by commitizen.
Run `pdm run cz commit` for an interactive prompt.

## Architecture

Strict layered architecture — never skip or merge layers:

- `models.py` — schema only, no query logic
- `selectors.py` — all DB reads (returns `QuerySet` or `Model | None`)
- `services.py` — mutations and side effects
- `api/v1/views.py` — HTTP layer, calls selectors/services only

Views never call `Model.objects` directly.

## Code Style

```bash
# Lint and format
pdm run ruff check .
pdm run ruff format .

# Type checking
pdm run mypy .
```

Every `.py` file must have an SPDX license header. If you're creating a new file, use your own name and the current year:

```python
# SPDX-FileCopyrightText: <year> <Your Name> <your@email.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later
```

If you're modifying an existing file, add your line below the existing one:

```python
# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
# SPDX-FileCopyrightText: <year> <Your Name> <your@email.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later
```

Pre-commit hooks enforce this automatically — install once with:

```bash
pdm run pre-commit install
```

## Testing

```bash
# Run all tests
make test

# Run specific app
pdm run pytest apps/<name>/tests/ -v

# With coverage
pdm run pytest --cov=apps/<name> apps/<name>/tests/
```

Coverage threshold: **90%**. Tests use `pytest`, `factory_boy`, and real DB (no mocks).
