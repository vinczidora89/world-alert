# world-alert

Internal service for configurable alerts on important world events. (Stub: the full README is phase-5 work.)

## Setup

```
uv sync
uv run python manage.py migrate
uv run python manage.py seed
```

## Test

```
uv run pytest
uv run python manage.py check
```

## Demo (offline, throwaway DB, local mock Slack)

```
scripts/demo.sh
```
