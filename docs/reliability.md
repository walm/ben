# Context, usage and recovery

## While chatting

- `/context` shows the transcript path, message count, last measured context and active instruction sources. Edits take effect at the next task.
- `/stats` or `/s` shows model calls, input and output tokens, cache reads and estimated cost for the session, including completed workers that report usage.
- `ben sessions --all` lists conversations across projects. Resume a session from its project directory.
- `ben stats` totals recorded usage across saved sessions. Older sessions without usage records are counted separately.

The token count beside **Done in** covers the whole turn. The status bar shows the latest model request. Context is its input plus output tokens. Speed includes the wait for the first token and any retry delays. It excludes local tool execution. Wider terminals also show elapsed milliseconds and the request's estimated cost when prices are available.

Ben learns the context window from the ChatGPT model catalog when it includes a numeric `context_window`. Run `ben model --list` once to refresh an existing sign-in, then start a chat. Set `--context-window N` to specify or override the window in tokens. Ben warns at 80% and 95%. A dash means the provider hasn't reported a measurement.

With `--json`, the final answer includes a `usage` object with cumulative session counters. `turns` counts completed requests. `input`, `output` and `cached` are token counts. `elapsed_ms` adds request times, including concurrent worker calls. `cost_usd_nanos` is the estimated total in billionths of a US dollar. `missing` and `unpriced` count calls excluded from this amount because usage or rates were unavailable.

## Estimating costs

Enter the input and output rates for your provider in USD per million tokens. For example, with hypothetical rates of USD 2 for input and USD 4 for output, the following sets a session limit of USD 0.50.

```sh
ben --input-price 2 --output-price 4 --max-cost 0.50
```

Rates accept up to three decimal places. They apply to every selected model for this invocation. Ben counts cache reads at the input rate and excludes discounts, special cache pricing and fees. ChatGPT subscriptions have no assumed rate. The estimate can differ from provider billing.

The limit applies **between requests**. One request may exceed it. When a completed call reaches the limit, Ben keeps the response and skips pending tool calls. It checks recorded session costs again on resume when you pass `--max-cost`. The limit requires both rates and disables workers. Missing usage or unpriced calls prevent further tools and requests under the limit. Start a fresh session to use a budget after an unpriced conversation.

## Reliability and local data

Ben retries selected transient connection errors, timeouts, rate limits and server errors up to three times. Backoff starts at 500 ms and doubles. A numeric `Retry-After` can extend the wait up to 30 seconds. Longer or date-based delays return control to the user. Receiving any model stream event prevents retries. A connection error can occur after the provider has received a request, so retries can incur additional usage.

Saved conversations use plaintext files under `$BEN_HOME/sessions` (default `~/.ben/sessions`). Each directory contains the editable `transcript.json`, the latest checkpoint in `accepted.json`, and the project path and cumulative counters in `usage.json`. These files may include sensitive prompts and tool results. Use `--no-session` to disable conversation and usage storage.

Ben rejects malformed transcripts and mismatched tool results before making a request. If a valid edit is followed by HTTP 400 or 422 on the first request, Ben restores the last checkpoint when available and preserves the edit as `rejected-<id>.json`. A rejection may have another cause, so review both copies before continuing. Ben stops on conflicting disk changes and never replays saved tool calls.

[Automation and history](automation.md) · [All guides](README.md)
