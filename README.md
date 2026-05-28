# toggleflow

Python SDK for [ToggleFlow](https://github.com/toggle-flow/ToggleFlow). Zero runtime dependencies — stdlib only.

## Installation

```bash
pip install toggleflow
```

## Quick Start

```python
from toggleflow import ToggleFlowClient

client = ToggleFlowClient(
    sdk_key="sdk_your_key_here",
    base_url="https://your-toggleflow-host",
)

client.init()

user = {"key": "user-123", "email": "user@example.com", "plan": "pro"}

# Boolean flag
dark_mode = client.get_bool_variation("dark-mode", user, False)

# String flag
theme = client.get_string_variation("theme", user, "light")

# Number flag
timeout = client.get_number_variation("request-timeout", user, 5000)

# JSON flag
config = client.get_json_variation("checkout-config", user, {})

# Clean up when done
client.close()
```

## API

### `ToggleFlowClient(sdk_key, base_url, poll_interval=30.0)`

| Parameter | Type | Default | Description |
|---|---|---|---|
| `sdk_key` | `str` | — | SDK key from your environment settings |
| `base_url` | `str` | — | URL of your ToggleFlow instance |
| `poll_interval` | `float` | `30.0` | Seconds between flag re-fetches. Set to `0` to disable polling. |

### `client.init()`

Fetches all flags and starts the SSE listener thread. Call once at startup before evaluating any flags.

### Variation methods

```python
client.is_enabled(flag_key, user)                        # bool
client.get_bool_variation(flag_key, user, fallback)      # bool
client.get_string_variation(flag_key, user, fallback)    # str
client.get_number_variation(flag_key, user, fallback)    # float
client.get_json_variation(flag_key, user, fallback)      # any
client.get_variation(flag_key, user, fallback=None)      # any — raw value
```

The `fallback` is returned when the flag doesn't exist or hasn't loaded yet.

### `client.on_change(flag_key, callback) -> unsubscribe`

Register a callback that fires whenever a flag changes. Use `'*'` to listen for any flag change.

```python
unsubscribe = client.on_change("dark-mode", lambda: print("dark-mode changed"))

# later
unsubscribe()
```

### `client.close()`

Stops the SSE listener and poll thread.

## Django / Flask usage

Call `client.init()` once at application startup and reuse the instance across requests:

```python
# app.py
from toggleflow import ToggleFlowClient

toggleflow = ToggleFlowClient(
    sdk_key=os.environ["TOGGLEFLOW_SDK_KEY"],
    base_url=os.environ["TOGGLEFLOW_URL"],
)
toggleflow.init()
```

## How it works

On `init()`, the SDK fetches all flag configs in a single request and stores them in memory. Evaluation runs entirely in-process — no round-trip per flag check.

A background daemon thread holds an open SSE connection to the server. When a flag changes, the server pushes an event and the SDK immediately re-fetches the flag list. If the connection drops, the thread reconnects automatically with exponential backoff (1s → 2s → 4s … capped at 30s).

ETag support is built in — polling requests include `If-None-Match` so the server returns `304 Not Modified` when nothing has changed.

Percentage rollouts use the same `sha256(flagKey + "." + userKey) % 100` hash as the server, ensuring consistent bucketing whether evaluation runs server-side or client-side.
