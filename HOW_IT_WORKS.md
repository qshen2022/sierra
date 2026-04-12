# How Sierra Works

Sierra is a CLI tool that scans source code repositories, discovers multi-step business workflows using an LLM, and optionally generates runnable conversational AI agents for each workflow. It is language-agnostic — no AST parsing, no tree-sitter, no language-specific logic. The LLM reads the raw source code directly.

## Pipeline Overview

```
repo path
    │
    ▼
┌──────────────┐
│  1. Walker   │  Enumerate files, filter junk, estimate tokens, fit to budget
└──────┬───────┘
       │  list[SourceFile]
       ▼
┌──────────────┐
│ 2. Discovery │  Send source code to Claude, get structured JSON back
└──────┬───────┘
       │  DiscoveryResult (list of Workflow objects)
       ▼
┌──────────────┐
│ 3. Validator │  Check every file:line citation against the actual repo
└──────┬───────┘
       │  dict[workflow_name → list[CitationStatus]]
       ▼
┌──────────────┐
│ 4. Formatter │  Generate Mermaid diagrams + markdown report
└──────┬───────┘
       │  workflow_map.md
       ▼
┌──────────────┐
│ 5. Generator │  (optional) Generate agent code per workflow
└──────────────┘
       │  agent.py, tools.py, workflow_spec.md, test_agent.py
       ▼
    sierra-output/
```

## Module-by-Module Breakdown

### `cli.py` — Entry Point

Click-based CLI. Accepts a repo path and options (`--focus`, `--generate`, `--framework`, `--model`, `--app-url`, `-o`). Orchestrates the pipeline: walk → discover → validate → format → (optionally) generate. Handles all error types with user-friendly messages and exit codes.

### `walker.py` — File Enumeration and Selection

**Job:** Turn a repo path into a list of `SourceFile` objects that fit within the LLM's context window.

Two-phase process:

1. **`enumerate_files(repo_path, focus?)`** — Walks the directory tree using `os.walk`. Applies three layers of filtering:
   - **Directory skip list** (`SKIP_DIRS`): `.git`, `node_modules`, `__pycache__`, `vendor`, `dist`, `build`, `.venv`, etc. Pruned in-place during walk so they're never descended into.
   - **Extension skip list** (`SKIP_EXTENSIONS`): Images, fonts, archives, binaries, compiled files, CSS, markdown.
   - **Filename skip list** (`SKIP_FILENAMES`): Lock files, `README.md`, `CHANGELOG.md`, `LICENSE`.
   
   Also skips: symlinks, files over 1MB, empty files, unreadable files. Uses `tiktoken` (`cl100k_base` encoding) to estimate token count per file.

2. **`select_files(files)`** — Separates business logic from tests/config, then fits business files into a 180K token budget:
   - Files under `tests/`, `test/`, `spec/`, `__tests__/`, `e2e/`, `cypress/` dirs → excluded.
   - Files matching `test_*`, `*_test.*`, `*.test.*`, `*.spec.*` patterns → excluded.
   - Files matching config patterns (`migrations/`, `.github/`, `Dockerfile`, `package.json`, etc.) → excluded.
   - Remaining files are sorted smallest-first and greedily packed until the token budget is exhausted. This maximizes the number of files in context.
   - Returns `(selected_files, was_truncated)` so the CLI can warn the user.

**`format_files_for_prompt(files)`** concatenates files into a single string with `--- FILE: path ---` delimiters for the LLM prompt.

### `schemas.py` — Data Models

Pydantic models defining the structured output the LLM must return:

- **`SourceLocation`** — `{file, line}` pair
- **`WorkflowStep`** — `{name, file, line, description}` 
- **`DecisionPoint`** — `{condition, file, line, branches[]}`
- **`Workflow`** — `{name, description, confidence, entry_point, steps[], decision_points[]}`
- **`DiscoveryResult`** — `{workflows[]}` (top-level container)

Confidence is constrained to `[0.0, 1.0]` via Pydantic's `ge`/`le` validators.

### `discovery.py` — LLM-Powered Workflow Discovery

**Job:** Send concatenated source files to Claude and parse the response into a `DiscoveryResult`.

Key mechanics:

- Loads a system prompt from `prompts/discovery.txt` that defines what a "workflow" is (multi-step business process with state transitions), gives positive/negative examples, and specifies the confidence scoring rubric.
- Constructs a user message with the JSON schema inline + all file contents.
- Asks for **raw JSON only** (no code fences, no explanation).
- Parses response with `DiscoveryResult.model_validate_json()`.
- **Resilience**: Strips markdown code fences if the LLM wraps output anyway. Searches for the first `{` if the LLM prepends text. Retries up to 5 times on parse failures, rate limits, timeouts, and connection errors with exponential backoff (5s base, doubling).
- **Error handling**: `AuthError` for bad API key, `ContextTooLongError` for token limit exceeded (suggests `--focus`), `DiscoveryError` for everything else.

### `validator.py` — Citation Verification

**Job:** Verify that every `file:line` reference in the LLM's output actually exists in the repo.

For each citation, checks:

1. **Path traversal** — Rejects any path that resolves outside the repo root.
2. **File existence** — Does the file exist?
3. **Line range** — Is the line number within the file's actual line count?
4. **Line content** — Is the referenced line actual code (not a blank line or comment)?

Each citation gets a status:
- `verified` — File exists, line is in range, line contains code.
- `partially_verified` — File exists but line is out of range, or line is a comment/blank.
- `unverified` — File not found, path traversal detected, or unreadable.

`summarize_validation()` aggregates counts per workflow for the CLI output.

### `formatter.py` — Mermaid Diagrams and Markdown Output

**Job:** Convert `DiscoveryResult` + validation results into a readable markdown report.

- **`workflow_to_mermaid(workflow)`** — Generates a `flowchart TD` diagram. Steps become rectangle nodes connected sequentially. Decision points become stadium-shaped nodes `([...])` with branches — deliberately avoids curly braces `{...}` because they break VS Code's markdown preview. Special characters are escaped.
- **`format_workflow_section(workflow, validation?)`** — Produces one markdown section per workflow: confidence score, validation summary as a blockquote, Mermaid diagram, steps table with file:line references, decision points list, entry point.
- **`format_discovery_output(result, validation_results?)`** — Assembles the full document, sorted by confidence descending.
- **`write_output(content, output_dir)`** — Writes `workflow_map.md` to the output directory.

### `generator.py` — Agent Code Generation

**Job:** For each discovered workflow, generate a complete runnable agent (Python files).

**Input assembly:**
- Collects all source files referenced by the workflow's entry point, steps, and decision points.
- If `--app-url` is set, also includes API route/service/action files from the repo so the LLM knows what endpoints exist.
- Falls back to the first 5 files if no referenced files are found.

**Two modes:**
- **Standalone (default):** Tools use mock data. The workflow spec notes the user can re-run with `--app-url` for live integration.
- **Live integration (`--app-url`):** The prompt instructs the LLM to generate `httpx`-based tools that call real API endpoints. The prompt is explicit: study the route files, use exact endpoints, make `BASE_URL` configurable via env var, handle auth flows, never invent endpoints.

**Framework support:** Loads a different system prompt per framework:
- `gen_claude.txt` — Anthropic SDK with tool_use, agentic loop, conversation history
- `gen_openai.txt` — OpenAI Agents SDK
- `gen_langgraph.txt` — LangGraph state machine with typed state and graph visualization

**Output parsing:** The LLM returns files delimited by `--- FILE: name ---` / `--- END FILE ---` markers. `_parse_file_blocks()` extracts them. Handles missing end markers.

**Post-processing pipeline** fixes three recurring LLM code generation bugs:
1. **`_fix_model_ids`** — Replaces hallucinated old model IDs (`claude-3-5-sonnet-*`, `claude-3-opus-*`, etc.) with the correct model string.
2. **`_fix_js_literals`** — Converts JavaScript-style `false`/`true`/`null` to Python `False`/`True`/`None` using regex on dict values and assignments.
3. **`_fix_tool_result_format`** — Injects missing `"type": "tool_result"` before `"tool_use_id"` in tool result dicts, with deduplication to avoid double-insertion.

**Security:** `write_agent_output()` sanitizes LLM-controlled filenames by stripping directory components (`Path(filename).name`) and rejecting paths that would escape the output directory.

### `prompts/` — System Prompts

| File | Purpose |
|------|---------|
| `discovery.txt` | Defines what a "workflow" is, gives examples/non-examples, specifies the confidence rubric and accuracy requirements for file:line citations |
| `gen_claude.txt` | Instructions for generating Anthropic SDK agents with tool_use, agentic loop, conversation history |
| `gen_openai.txt` | Instructions for generating OpenAI Agents SDK agents |
| `gen_langgraph.txt` | Instructions for generating LangGraph state machine agents with typed state |

## Data Flow Example

Running `sierra /path/to/travel-app --generate --app-url http://localhost:3001`:

```
1. Walker scans /path/to/travel-app
   → 51 files, 47,851 tokens (fits in 180K budget)

2. Discovery sends all 51 files to Claude
   → 5 workflows: Flight Booking (90%), Hotel Booking (90%),
     Trip Modification (85%), User Auth (80%), Cancellation (80%)

3. Validator checks all file:line references
   → Flight Booking: 9 verified, 0 partial, 0 unverified
   → Hotel Booking: 10 verified, 0 partial, 0 unverified
   → ...

4. Formatter generates workflow_map.md with Mermaid diagrams

5. Generator creates per-workflow agent directories:
   sierra-output/
   ├── flight_booking/
   │   ├── agent.py      (conversation loop using Anthropic SDK)
   │   ├── tools.py      (httpx calls to localhost:3001)
   │   ├── workflow_spec.md
   │   └── test_agent.py
   ├── hotel_booking_workflow/
   │   └── ...
   └── workflow_map.md
```

## Claude API Integration

Plain HTTP via the Anthropic Python SDK. No special protocol — just `client.messages.create()` with text in, text out. There are exactly two call sites.

### Discovery Call (`discovery.py`)

```python
client = anthropic.Anthropic()          # reads ANTHROPIC_API_KEY from env
response = client.messages.create(
    model=model,                        # default: claude-sonnet-4-20250514
    max_tokens=16384,
    system=system_prompt,               # from prompts/discovery.txt
    messages=[{"role": "user", "content": user_message}],
)
```

Sends all source files as a single user message. Expects raw JSON back — no tool_use, no structured output mode, no streaming. The prompt says "return ONLY valid JSON." The response text is parsed with `DiscoveryResult.model_validate_json()` (Pydantic).

### Generation Call (`generator.py`)

```python
response = client.messages.create(
    model=model,
    max_tokens=16384,
    system=system_prompt,               # from prompts/gen_claude.txt (or openai/langgraph)
    messages=[{"role": "user", "content": user_message}],
)
```

Same pattern. Sends workflow spec + relevant source files. Expects file blocks back (`--- FILE: name ---` delimited text), parsed by `_parse_file_blocks()`.

### What it does NOT use

- No tool_use / function calling on the analysis side
- No streaming
- No JSON mode / structured output API feature
- No batching
- No prompt caching
- No MCP or any other protocol

It's the simplest possible integration: one-shot synchronous `messages.create`, parse the text response, retry on failure. Structured output is enforced purely by prompt instruction + Pydantic validation after the fact — if parsing fails, it retries up to 5 times with exponential backoff.

## Test Coverage

Tests cover the non-LLM modules:

- **`test_walker.py`** — File enumeration, directory/extension filtering, `node_modules` skipping, `--focus` subdirectory support, empty repo error, test/config file separation, token budget truncation.
- **`test_validator.py`** — Verified citations, missing files, out-of-range lines, comment-only lines.
- **`test_formatter.py`** — Mermaid output validity, no curly braces (VS Code compat), stadium shapes for decisions, empty discovery result, workflow section formatting.

## Key Design Decisions

1. **No AST, no language parsers.** The LLM reads raw source code. This makes Sierra language-agnostic but means accuracy depends on code structure and the LLM's ability to understand it.

2. **Token budget with greedy packing.** Smallest files first maximizes the number of files in context. Tests and config are excluded entirely to save tokens for business logic.

3. **Citation validation as a trust layer.** The LLM's file:line references are checked against the actual repo. This catches hallucinated paths, wrong line numbers, and stale references — giving users a concrete accuracy metric.

4. **Post-processing over prompt engineering.** Instead of trying to prevent LLM code generation bugs via prompting alone, Sierra fixes the three most common bugs deterministically after generation. This is more reliable than asking the LLM to "not hallucinate old model IDs."

5. **Path traversal prevention.** Both the validator and the generator sanitize paths to prevent LLM-controlled strings from escaping the repo root or output directory.
