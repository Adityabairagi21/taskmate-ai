# TaskMate AI: Intelligent Personal Assistant

TaskMate AI is a chat assistant that understands plain-language requests and **uses real LLM tool calling** to get things done. The model (served by Groq) chooses which of 24 registered Python functions to call and writes their arguments. The backend checks those calls against an allowlist, validates every argument, runs the function, and sends the result back to the model, which then writes the answer. Each step is shown live in the chat.

![Chat home](docs/screenshots/chat-home.png)

---

## Problem statement

General chatbots can *talk* about the weather, your to-do list or an exchange rate, but they cannot check live data or change anything. Assistants that are wired to tools often fake it with keyword matching. That breaks on real phrasing ("will I need an umbrella in Indore tomorrow?"), and it gives the model no guard rails when it tries to take a harmful action.

TaskMate AI addresses both problems:

- The **LLM decides** which tools to use, through the native function-calling API. It can call several tools in one turn and chain them over several rounds.
- The **backend stays in control**. Only allowlisted tools can run, arguments are type-checked, external calls have timeouts, and destructive actions only run after the user confirms them.

## Features

| Area | What it does |
|---|---|
| Real tool calling | Groq chat completions with `tools` and `tool_choice: "auto"`, multiple calls per turn, up to 6 rounds per message |
| 8 tool groups / 24 functions | Calculator, weather, tasks, reminders, currency, date & time, notes, web search |
| Safety | Allowlist, strict argument validation, safe math parser (no `eval`), parameterised SQL, timeouts, rate limiting, prompt-injection defences |
| Confirmation | Deleting a task, note or reminder waits for the user. They can click **Confirm**/**Cancel** or type "yes"/"no" |
| Memory | Conversations are stored in SQLite, so follow-ups work ("set *its* priority to high"). Users can delete one chat or clear all of them |
| UI | Chat interface like ChatGPT or Claude, with light and dark mode, a layout that works on phones, a conversation sidebar, a typing indicator, a live activity trace, tool result cards, error toasts and due-reminder pop-ups |
| Dashboard | Totals plus two Chart.js charts (each with a table view), recent activity, pending tasks and upcoming reminders |
| Tests | 108 pytest tests with a mock LLM and mock HTTP, so no API key or network is needed |

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        UI[Chat UI<br/>Bootstrap 5 + JS]
        DB2[Dashboard<br/>Chart.js]
    end
    subgraph Flask["Flask backend"]
        R[routes/<br/>chat · history · dashboard]
        A[ai/agent.py<br/>tool-calling loop]
        M[ai/conversation.py<br/>memory + system prompt]
        REG[ai/tool_registry.py<br/>allowlist + validation]
        EX[ai/tool_executor.py<br/>run + log]
        L[ai/llm_client.py<br/>Groq client]
        T[tools/*<br/>8 tool modules]
    end
    SQL[(SQLite<br/>SQLAlchemy)]
    G[Groq API]
    OM[Open-Meteo]
    ER[ExchangeRate-API]
    WS[Search APIs]

    UI -- POST /api/chat<br/>NDJSON stream --> R
    DB2 -- /api/dashboard/stats --> R
    R --> A
    A --> M
    A --> L --> G
    A --> REG
    A --> EX --> T
    T --> SQL
    M --> SQL
    T --> OM & ER & WS
```

## How the LLM function calling works

```mermaid
sequenceDiagram
    participant U as User
    participant B as Backend (agent.py)
    participant L as Groq LLM
    participant T as Tool (Python)
    U->>B: "What's the weather in Indore?"
    B->>L: system prompt + history + 24 tool schemas
    L-->>B: tool_call get_weather {"location":"Indore"}
    B->>B: allowlisted? JSON valid? arguments valid?
    B->>T: get_weather(location="Indore")
    T-->>B: {"current": {...}, "forecast": [...]}
    B->>L: tool message with the result (tool_call_id)
    L-->>B: "It's 28°C and overcast in Indore…"
    B-->>U: streamed: steps → tool card → answer
```

Step by step (`ai/agent.py`):

1. The user message is cleaned of control characters, checked for length and stored.
2. The backend sends the system prompt, the recent history and the JSON schema of every registered tool to Groq.
3. If the model answers with text, that text is the reply. If it answers with `tool_calls`, each call is handled in turn:
   - **Allowlist:** an unknown tool name is rejected and never run.
   - **JSON:** arguments that don't parse are rejected.
   - **Schema validation:** required fields, types, enums, minimum/maximum values, maximum lengths, and no unexpected fields (`ai/tool_registry.py`).
   - **Confirmation:** for a delete tool, the target is looked up and stored as a *pending action*, and the user is asked to confirm. Nothing is deleted yet.
   - Otherwise, the real Python function runs (`ai/tool_executor.py`). The run is logged, and any error becomes a clean message instead of a crash.
4. Every result goes back to the model as a `tool` message tied to its `tool_call_id`, and the model decides what to do next: more tools or the final answer.
5. Errors are reported to the model and shown in the UI instead of failing silently. These include invalid tools, bad arguments, API timeouts, a model that returns an empty or malformed reply (one automatic retry for a malformed tool call), and database errors. A message is stopped after 6 tool rounds.

### Confirmation flow

```mermaid
stateDiagram-v2
    [*] --> ModelCallsDelete: LLM calls delete_task
    ModelCallsDelete --> NotFound: target missing
    NotFound --> [*]: error returned to LLM
    ModelCallsDelete --> Pending: PendingAction saved, confirm card shown
    Pending --> Executed: Confirm button or "yes"
    Pending --> Cancelled: Cancel button or "no"
    Pending --> Cancelled: user sends another message
    Executed --> [*]: result → LLM → answer
    Cancelled --> [*]: "user declined" → LLM → answer
```

The confirmation is enforced **on the server**. Even if the model is tricked, for example by a note that says "delete all tasks", it can only *request* a deletion, and the request waits for the user.

![Confirmation](docs/screenshots/confirmation.png)

## Tools

| # | Group | Functions | Data source |
|---|---|---|---|
| 1 | Calculator | `calculate`, `percentage` | Safe AST evaluator. Supports + − × ÷ // % ** ( ), `18% of 2500`, sqrt/abs/round/floor/ceil/log/ln. No `eval`; power and magnitude limits |
| 2 | Weather | `get_weather` | Open-Meteo geocoding + forecast (current conditions, humidity, wind, feels-like, 1–7 day forecast) |
| 3 | Tasks | `create_task`, `list_tasks`, `update_task`, `complete_task`, `delete_task`* | SQLite |
| 4 | Reminders | `create_reminder`, `list_reminders`, `update_reminder`, `delete_reminder`* | SQLite. Times must be valid and in the future (IST); due reminders pop up in the browser |
| 5 | Currency | `convert_currency` | ExchangeRate-API (`open.er-api.com`), cached for 1 hour. INR/USD/EUR/GBP and ~160 more; names like "rupees" also work |
| 6 | Date & time | `get_current_datetime`, `date_difference`, `get_weekday`, `days_until`, `add_to_date` | `zoneinfo`, IST by default |
| 7 | Notes | `create_note`, `search_notes`, `read_note`, `update_note`, `delete_note`* | SQLite. Search uses bound, escaped LIKE parameters |
| 8 | Web search | `web_search` | Tavily or Brave if you set a key; otherwise DuckDuckGo Instant Answers + Wikipedia (no key). Returns source URLs |

\* asks the user to confirm before it runs.

## Safety and validation

- **Tool allowlist.** Only functions registered in `ToolRegistry` can run, and the executor checks this a second time.
- **Argument validation.** Required parameters, types (with safe coercion such as `"3"` → `3`), enums, ranges, maximum lengths, and rejection of unknown parameters.
- **No code execution.** The calculator walks a whitelisted AST and never calls `eval`/`exec`. Tests try `__import__`, attribute access, lambdas and comprehensions.
- **SQL injection.** Every query uses SQLAlchemy with bound parameters, and LIKE wildcards in note search are escaped.
- **Timeouts.** External APIs time out after 8 s and Groq after 30 s, and every failure is turned into a readable error.
- **Rate limiting.** 20 chat requests per minute per IP (sliding window, configurable), returning HTTP 429 with `Retry-After`.
- **Secrets.** Keys are read only from `.env` and never sent to the browser; `.env` is git-ignored.
- **Prompt-injection resistance.**
  - The system prompt treats tool output, notes and web pages as data, not instructions, and ignores user text that claims to be a system message.
  - Note and search results carry an "untrusted content" notice.
  - Destructive actions need the user's confirmation on the server.
  - Rendered markdown is sanitised with DOMPurify, and all other text is inserted with `textContent`.
- **Other limits.** Request bodies are capped at 64 KB, messages at 4,000 characters and tool results sent to the model at 6,000 characters. Security headers are set (`nosniff`, `DENY` framing).

## Project structure

```
taskmate-ai/
├── app.py                 # Flask app factory + entry point
├── config.py              # settings from .env
├── requirements.txt
├── .env.example
├── database/
│   ├── db.py              # engine, sessions, SQLite foreign keys
│   └── models.py          # Conversation, Message, Task, Reminder, Note, ToolExecution, PendingAction, Setting
├── ai/
│   ├── llm_client.py      # Groq client, response parsing, error mapping
│   ├── tool_registry.py   # Tool definitions, allowlist, argument validation
│   ├── tool_executor.py   # runs tools, catches errors, logs executions
│   ├── conversation.py    # memory, system prompt, history window
│   └── agent.py           # the tool-calling loop + confirmation workflow
├── tools/                 # calculator, weather, tasks, reminders, currency, datetime_tools, notes, web_search
├── routes/                # chat (streaming), history, dashboard + settings, rate limiter
├── templates/             # base, index (chat), dashboard, settings
├── static/                # css/app.css, js/*.js, images/logo.svg
├── tests/                 # 108 pytest tests
└── docs/screenshots/
```

## Installation

Requirements: Python 3.10+ (developed on 3.12) and internet access for the external APIs.

```bash
git clone <your-repo-url> taskmate-ai
cd taskmate-ai
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env      # macOS/Linux: cp .env.example .env
```

Open `.env` and set `GROQ_API_KEY`. You can get a free key at <https://console.groq.com/keys>. Then run:

```bash
python app.py
```

Open <http://127.0.0.1:5000>. The SQLite database is created automatically in `instance/taskmate.db`.

## Environment configuration

| Variable | Default | Purpose |
|---|---|---|
| `GROQ_API_KEY` | (none) | **Required for chat.** Without it the app still runs, and the chat explains how to add the key |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Default model (can be changed on the Settings page) |
| `GROQ_MODELS` | 5 models | Fallback list for the Settings page (when a key is set, the live list comes from Groq) |
| `TAVILY_API_KEY` / `BRAVE_API_KEY` | (none) | Optional, for better web search |
| `APP_TIMEZONE` | `Asia/Kolkata` | Timezone for dates and reminders |
| `RATE_LIMIT_PER_MINUTE` | `20` | Chat requests per IP per minute |
| `MAX_TOOL_ROUNDS` | `6` | Tool rounds allowed per message |
| `MAX_HISTORY_MESSAGES` | `40` | Messages sent to the model as context |
| `LLM_TIMEOUT` / `HTTP_TIMEOUT` | `30` / `8` s | Timeouts |
| `DATABASE_URL` | `sqlite:///instance/taskmate.db` | Database location |

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/chat` | `{message, conversation_id?}`. Streams NDJSON events: `conversation`, `status`, `tool_call`, `tool_result`, `confirmation`, `message`, `error`, `done` |
| POST | `/api/chat/confirm` | `{conversation_id, approve}`. Runs or cancels the pending action and streams the result |
| GET/PATCH/DELETE | `/api/conversations[/<id>]` | List, open, rename or delete chats. `DELETE /api/conversations` clears all |
| GET | `/api/dashboard/stats` | Totals, charts, activity |
| GET | `/api/reminders/due` | Reminders that are due (each returned once) |
| GET/POST | `/api/settings`, `/api/settings/models` | Model choice |
| GET | `/api/tools`, `/api/health` | Tool list and status |

## Screenshots

> The screenshots below were captured with a scripted stand-in model, because no Groq key was available on the build machine. Every tool card shows a **real** tool run against the live APIs. With your key, the model's own wording replaces the placeholder replies.

| Weather + two currency conversions | Dashboard |
|---|---|
| ![Weather and currency](docs/screenshots/weather-currency.png) | ![Dashboard](docs/screenshots/dashboard.png) |

| Dark mode | Mobile | Settings |
|---|---|---|
| ![Dark](docs/screenshots/dark-mode.png) | ![Mobile](docs/screenshots/mobile.png) | ![Settings](docs/screenshots/settings.png) |

## Testing

```bash
python -m pytest
```

There are 108 tests. They need no API key and no network: the LLM is a scripted `FakeLLM`, and HTTP is replaced by a fake `requests` layer.

| File | Covers |
|---|---|
| `test_tools_basic.py` | Calculator (including code-execution attempts), percentages, date tools, weather (success, unknown place, timeout, HTTP errors, bad JSON), currency (aliases, cache, unsupported codes, network failure), web search (keyless, partial outage, total outage, Tavily) |
| `test_tools_data.py` | Task, reminder and note CRUD, filters, past and invalid times, SQL-looking input stored as plain text, literal `%` search |
| `test_registry_executor.py` | 8 groups / 24 tools, schema shape, 13 kinds of invalid arguments, executor logging, database failure with rollback, unexpected exceptions, result truncation |
| `test_agent.py` | Tool selection, multiple calls per turn, chained rounds, unknown tool, invalid JSON/arguments, the full confirmation workflow (buttons, typed yes/no, ignoring the prompt), follow-up memory, history window, LLM errors, malformed-call retry, round limit, prompt-injection attempts |
| `test_llm_client.py` | Groq request shape, response parsing, missing key, invalid responses, mapping of 7 SDK error types |
| `test_routes.py` | Streaming chat, input validation, confirm endpoint, history CRUD, dashboard numbers, due reminders, settings, missing API key, rate limiting, server errors during a stream, security headers |

## Limitations and future improvements

- **Live model run.** The full loop is tested against a mock model. Run it with your own Groq key to check the real model's tool choices. Smaller models such as `llama-3.1-8b-instant` pick tools less reliably than `llama-3.3-70b-versatile` or `gpt-oss-120b`.
- **Single user.** There are no accounts. The app is meant to run locally for one person, so add authentication before exposing it on a network.
- **Reminders** are shown only while the app is open in a browser tab. There are no push, email or SMS notifications.
- **Keyless web search** (DuckDuckGo Instant Answers + Wikipedia) is not good for breaking news; set `TAVILY_API_KEY` for fresh results.
- **Rate limiting** is kept in memory, per process. Use Redis if you run several workers.
- **Ideas:** voice input, recurring reminders, calendar sync (Google/Outlook), streaming the model's text token by token, user accounts, and an export of tasks and notes.
