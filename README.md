# agentic-interaction-ws2627

Tool-calling agent for the _Agentic Interaction_ exercises (Ulm University, WS 2026/27).

## Setup

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env   # then fill in OPENAI_API_KEY
```

Configuration is read from the environment; `.env` is only a fallback (environment variables win).

| Variable          | Meaning                                                                            |
| ----------------- | ---------------------------------------------------------------------------------- |
| `OPENAI_BASE_URL` | OpenAI-compatible endpoint (default: Groq, `https://api.groq.com/openai/v1`)       |
| `MODEL`           | model name (default: `openai/gpt-oss-20b`)                                         |
| `OPENAI_API_KEY`  | API key                                                                            |
| `DATA_BASE_URL`   | mock data, `https://jhbelz.github.io/agentic-interaction-data/v1`                  |
| `CONDITION`       | `preview` or `direct` (required, see [Conditions](#conditions-preview-and-direct)) |
| `AUTO_APPROVE`    | `1` approves every irreversible action in `preview` without asking (default: `0`)  |
| `NOW`             | optional, replaces `now` from `context.json` (see [Trigger mode](#trigger-mode))   |

## Run

```bash
uv run python -m agent "Was steht am 29.10.2026 im Kalender?"
uv run python -m agent "What is on 29 Oct 2026 and on 30 Oct 2026?"
uv run python -m agent "How do I get to Munich on 29 Oct 2026, and do I need an umbrella?"
```

The answer is printed to stdout with exit code 0. Errors go to stderr: exit code 1 if the run
failed (model call failed or step limit reached), 2 for a usage or configuration error (including a
missing or invalid `CONDITION` or an invalid `NOW`).

## Trigger mode

```bash
uv run python -m agent --trigger
```

`NOW` has the same format as `now` in the context (`YYYY-MM-DDTHH:MM`, e.g. `2026-10-29T23:10`).

Without a question, the agent decides for itself whether there is anything to do. It is a single
run, as a cron entry would start it: it reads the context once, acts at most once, and exits.

1. It reads `context.json` from `DATA_BASE_URL` on every run: current time (`now`), quiet hours,
   home city and signals. If `NOW` is set, it replaces `now`. This also applies to the
   `get_context` tool, so the model sees the same time as the trigger.
2. The **code** decides, not the model (`decide()` in `agent/trigger.py`):
   - within the quiet hours (e.g. `22:00`–`07:00`, which wraps past midnight; the start time counts
     as quiet, the end time no longer does): do nothing,
   - no signal in the context: do nothing.

   In both cases the reason is printed to stdout and the run ends with exit code 0 without any
   model call. Staying silent is a correct result, not an error.
3. Otherwise the first signal becomes a task (`build_task()`), and the normal agent loop works on
   it like on a question. The task tells the model to create an appointment only if the tool
   results show a solution that really fits, and otherwise to create nothing and explain why.

Whether the agent asks before creating an appointment is still decided by `CONDITION`, not by the
trigger. The task text is the same in both conditions. As before, the answer (or the reason for
doing nothing) goes to stdout, and plan, question and report go to stderr. If `context.json` cannot
be read or is malformed, the run fails with exit code 1.

Inside the quiet hours (does nothing and says why):

```bash
NOW=2026-10-29T23:10 CONDITION=direct uv run python -m agent --trigger
# Nothing to do: it is 23:10, within the quiet hours (22:00-07:00), so the agent stays silent (1 signal(s) not acted on).
```

Outside the quiet hours (works on the signal: no travel time between the standup in Ulm and the
workshop in Munich):

```bash
NOW=2026-10-29T07:20 CONDITION=direct uv run python -m agent --trigger
```

With the mock data there is no feasible solution: the standup ends at 10:00 in Ulm, and the last
train to Munich leaves at 09:12. So the agent creates nothing and reports that.

To test the case without a signal, serve a local copy of the mock data (README of the data
repository, "Ohne Netz") and set `"signals": []` in its `v1/context.json`:

```bash
git clone https://github.com/jhbelz/agentic-interaction-data.git
cd agentic-interaction-data && python -m http.server 8000   # after editing v1/context.json
DATA_BASE_URL=http://localhost:8000/v1 CONDITION=direct uv run python -m agent --trigger
# Nothing to do: the context contains no signal.
```

## Conditions: preview and direct

`CONDITION` decides what happens before an **irreversible** tool runs. Which tools are irreversible
is defined in one place: `IRREVERSIBLE_TOOLS` in `agent/tools/tool_schema.py` (currently only
`create_appointment`). All other tools run without asking in both conditions.

```bash
CONDITION=preview uv run python -m agent "Block one hour of buffer for me on 29 Oct 2026 at 17:00."
CONDITION=direct  uv run python -m agent "Block one hour of buffer for me on 29 Oct 2026 at 17:00."
CONDITION=preview AUTO_APPROVE=1 uv run python -m agent "..."   # preview without the question
```

- `preview`: before the tool calls of a step run, the agent prints the plan (the calls the model
  asked for, irreversible ones marked). Then it asks before each irreversible call, one at a time
  (`[y/N]`). Only `y`/`yes` (or `j`/`ja`) approves; `n`, an empty line or no input at all (e.g.
  `< /dev/null`) deny. After a denial the model gets "not approved" as the tool result, keeps
  planning, and the run ends normally (exit code 0).
- `direct`: the agent executes and reports each irreversible action afterwards.
- Missing or any other value: the agent does not run (exit code 2).

Plan, question and report go to stderr, so stdout stays the answer only.

The model never learns the condition: system prompt, tools and model are the same in both
conditions, and the plan is built from the tool calls the model already asked for (no extra model
call). The only difference is what happens between "the model asks for an irreversible tool" and
"the tool runs".

### Which Amershi guideline the approval dialog violates

<!-- Draft: check and adapt, these should be your own words -->
The dialog violates **G9 "Support efficient correction"**: the user can only answer yes or no, so to
change the proposed appointment (e.g. another time or title) they have to deny it and start a new run
with a new request. It also violates **G12 "Remember recent interactions"**, because every run starts
from scratch and the agent asks the same question again even if the user approved or denied the same
kind of action a moment ago.

## How the loop works

Each step is one model call. If the model requests tools, they are executed and their results are
sent back to the model in the next step.

The run ends when the model answers without requesting a tool, or as an error after `max_steps`
(default: 8) steps without an answer.

Errors a tool reports (invalid date, invalid or unknown city, no data for a day, HTTP failure,
malformed arguments, unknown tool) are passed back to the model as the tool result instead of
aborting the run.

The system prompt is in `agent/SYSTEM_PROMPT.md`.

After the answer (or the error), a token summary is printed to **stderr**, so stdout stays the
answer only:

```
Tokens used: 3412 | remaining this minute: 4588
```

`used` is the sum of `usage.total_tokens` over all model calls of the run. `remaining` is the
`x-ratelimit-remaining-tokens` response header of the last model call (Groq's free tier: 8000
tokens per minute, refilled continuously, so it is a snapshot). No extra API call is made. Providers
that do not send the header show `unknown`. Both values are also logged in `run_end`.

## Tools

All data is read via HTTP GET from `DATA_BASE_URL`. HTTP 404 means "no data" and is returned to the
model as a `not_found` result, never as a crash.

The only tool that writes is `create_appointment`. It appends one JSON line per appointment to
`var/calendar.jsonl` (not committed), with the same fields as the mock appointments (`id`, `date`,
`start`, `end`, `all_day`, `title`, `location`). The mock data stay unchanged, and `get_calendar_day`
still reads only the mock data, so created appointments do not show up in lookups. Times are 24h
`HH:MM`, and `end` must be after `start`.

| Tool                 | Reads (under `DATA_BASE_URL`)     | Used for                                                                    |
| -------------------- | --------------------------------- | --------------------------------------------------------------------------- |
| `create_appointment` | — (writes `var/calendar.jsonl`)   | creating an appointment (irreversible: needs approval in `preview`)         |
| `get_calendar_day`   | `calendar/{date}.json`            | appointments of one day                                                     |
| `get_weather`        | `weather/{city}/{date}.json`      | forecast for one city and day (temperature, condition, rain, wind)          |
| `get_connections`    | `transit/{from}/{to}/{date}.json` | train connections between two cities on one day                             |
| `get_context`        | `context.json`                    | current date/time, home city, quiet hours (relative dates, unknown start)   |
| `get_data_coverage`  | `index.json`                      | which cities, routes and date range exist (`endpoints`, `version` left out) |

Weather and connections exist only for some days; a city or day listed by `get_data_coverage` does
not guarantee data for every day.

### City names

The data repo identifies cities by a short name (`ulm`, `muenchen`) but defines no rule for other
cities. This project uses the following convention:

- German cities by their German name, all other cities by their English name
- lowercase; umlauts become `ae`/`oe`/`ue`/`ss`, other accents are dropped (`Kraków` → `krakow`)
- spaces become `-` (`New York` → `new-york`)

The model is told this rule in the tool descriptions (`CITY_DESCRIPTION`). The tool functions only
convert the spelling (`_normalize_city`); they do not translate names, so `Munich` becomes `munich`
and returns `not_found`. That result tells the model to check `get_data_coverage` for the valid names
and retry. Names that cannot be turned into a valid short name (e.g. containing `/` or `.`) are
rejected as `invalid_input`.

## Adding a tool

1. Write the function in `agent/tools/functions.py`. It takes `(config: Config, arguments: dict)`
   and returns a `ToolOutcome`:
   - `content`: what the model sees (include an `error` key on failure)
   - `status`: `success`, `not_found`, `invalid_input` or `failed`
   - `summary`: extra fields for the log
   - `message`: one line for the log

   Reuse the helpers: `_fetch_json(url, label, not_found=...)` for the HTTP request and error
   handling, `_validate_date` for `YYYY-MM-DD` arguments, `_normalize_city` for city arguments.
   A tool without arguments still takes `arguments` (name it `_arguments`).

2. Register it in `TOOLS_SCHEMAS` in `agent/tools/tool_schema.py` with a `Tool(description=..., run=...)`.
   The description is the OpenAI function-calling schema (name, purpose, JSON-schema parameters);
   its `name` must match the dictionary key. Use `DATE_DESCRIPTION` / `CITY_DESCRIPTION` for date and
   city parameters; a tool without arguments uses `{"type": "object", "properties": {}}`.
3. If the model needs guidance on when to use it, extend `agent/SYSTEM_PROMPT.md`.
4. If the tool cannot be undone, add its name to `IRREVERSIBLE_TOOLS` in `agent/tools/tool_schema.py`.
   Never mention the condition or approval in its description.

The loop picks up every registered tool automatically.

## Logs

Each run writes `logs/<UTC timestamp>-<run id>.jsonl` (not committed). One JSON object per line:

```json
{
  "timestamp": "...",
  "level": "INFO",
  "run_id": "bd13ab",
  "condition": "preview",
  "origin": "request",
  "task": "tool_result",
  "tool": "get_calendar_day",
  "options": { "status": "success", "events": 3 },
  "message": "3 event(s) on 2026-10-29"
}
```

- `condition` (`preview` or `direct`) is on every line.
- `origin` is on every line: `request` for a run with a question, `trigger` for `--trigger`.
- `task` is the step (`run_start`, `llm_request`, `llm_response`, `tool_call`, `tool_result`, `error`,
  `run_end`). In `preview`, an irreversible call adds `approval_request` followed by
  `approval_granted` or `approval_denied` (with `options.auto_approve`).
- A triggered run logs `trigger_decision` right after `run_start`. Its message is the reason, and
  its options are `act` (true/false), `now`, `now_source` (`env` if `NOW` was set, else `context`),
  `quiet_hours`, `signal` (the signal that triggered the run, or `null`) and `agent_task` (the task
  built from the signal, or `null`).
- `options.status` is `success`, `not_found`, `invalid_input`, `failed`, `denied` (not approved) or
  `skipped` (triggered run with nothing to do)
- `level` (`INFO`, `WARNING`, `ERROR`, `ERROR`; a line without status is `INFO`, an unknown status `WARNING`).
- The last line of a run is `run_end`, and its `options.status` shows whether the run ended with an
  answer (`success`), an error (`failed`), or, for a triggered run, without acting (`skipped`).
- Hitting the step limit is also logged as `error` with `error_type: StepLimit`.

## Dependencies

Managed with uv. After changing dependencies, regenerate `requirements.txt`:

```bash
uv export --no-dev --no-hashes -o requirements.txt
```
