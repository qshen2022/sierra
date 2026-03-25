# Sierra

Sierra scans any source code repository, discovers business workflows embedded in the code, and generates AI agents that can execute those workflows conversationally.

**Point it at a repo. Get a workflow map. Generate agents that talk to your real app.**

## What it does

1. **Discovers workflows** — Scans your codebase and identifies multi-step business processes: booking flows, approval chains, onboarding sequences, state machines. Outputs a visual workflow map with Mermaid diagrams, step-by-step breakdowns, and source citations (file:line).

2. **Validates citations** — Every discovered workflow includes file:line references back to your source code. Sierra checks that each citation actually exists, so you can trust the output.

3. **Generates AI agents** — For each workflow, generates a complete, runnable conversational agent (Python) that can walk users through the workflow interactively. Supports Claude, OpenAI, and LangGraph as generation targets.

4. **Live integration** — With `--app-url`, generated agents make real HTTP calls to your running application instead of using mock data. The agents call your actual API endpoints.

## How it works

```
sierra <repo-path>

Step 1: File Walker
  Walk the repo, skip junk (node_modules, dist, __pycache__, etc.)
  Filter out test files, config, migrations, generated code
  Estimate tokens, smart-select files that fit the LLM context window

Step 2: LLM Discovery
  Send source files to Claude
  "Identify multi-step business workflows in this code"
  Get back structured JSON: workflow names, steps, decision points, confidence scores

Step 3: Citation Validation
  Check every file:line reference the LLM returned
  Mark each as verified / partially verified / unverified

Step 4: Format Output
  Generate Mermaid diagrams for each workflow
  Write workflow_map.md with diagrams + tables + source citations

Step 5 (optional): Agent Generation
  For each workflow, send workflow spec + relevant source files to the LLM
  Generate agent.py (conversation loop), tools.py (API calls), test_agent.py
  Post-process: fix model IDs, JS literals, tool result format
```

There are no AST parsers, no tree-sitter, no language-specific code. The LLM reads the code directly. This means Sierra works on **any language** — Python, TypeScript, Go, Java, Ruby, Rust, whatever.

## Install

```bash
pip install anthropic click pydantic tiktoken httpx
```

## Usage

```bash
export ANTHROPIC_API_KEY=sk-ant-...

# Discover workflows (any repo, any language)
python -m sierra.cli /path/to/your/repo

# Focus on a subdirectory
python -m sierra.cli /path/to/your/repo --focus src/lib

# Discover + generate agents (standalone with mock tools)
python -m sierra.cli /path/to/your/repo --generate

# Discover + generate agents with live API integration
python -m sierra.cli /path/to/your/repo --generate --app-url http://localhost:3000

# Generate for a different framework
python -m sierra.cli /path/to/your/repo --generate --framework openai
python -m sierra.cli /path/to/your/repo --generate --framework langgraph

# Custom output directory
python -m sierra.cli /path/to/your/repo -o ~/Desktop/results
```

## Output

### Discovery: `workflow_map.md`

A markdown document with one section per discovered workflow:

- Confidence score (0-100%)
- Citation validation summary
- Mermaid flowchart diagram
- Steps table with file:line references
- Decision points with branch conditions

### Generation: `sierra-output/{workflow-name}/`

Each generated agent includes:

| File | Description |
|------|-------------|
| `agent.py` | Runnable conversational agent with tool definitions and agentic loop |
| `tools.py` | Tool implementations — mock data (default) or real HTTP calls (`--app-url`) |
| `workflow_spec.md` | Human-readable workflow specification |
| `test_agent.py` | Basic test scaffolding |

Run a generated agent:

```bash
cd sierra-output/flight_booking
export ANTHROPIC_API_KEY=sk-ant-...
python agent.py
```

## Example

Running Sierra on a travel booking app:

```
$ python -m sierra.cli ~/code/jexpedia --app-url http://localhost:3001

Sierra v0.1.0 — scanning /Users/qifei/code/jexpedia

Step 1/3: Scanning files...
  Found 51 source files (47,851 tokens)
Step 2/3: Discovering workflows...
  Found 5 workflow(s)
Step 3/3: Validating citations & formatting output...
  Flight Booking Workflow: 9 verified, 0 partial, 0 unverified
  Hotel Booking Workflow: 10 verified, 0 partial, 0 unverified
  Trip Modification Workflow: 11 verified, 1 partial, 0 unverified
  User Authentication Workflow: 7 verified, 2 partial, 0 unverified
  Booking Cancellation Workflow: 9 verified, 0 partial, 0 unverified

Discovered workflows:
  1. Flight Booking Workflow (90% confidence)
  2. Hotel Booking Workflow (90% confidence)
  3. Trip Modification Workflow (85% confidence)
  4. User Authentication Workflow (80% confidence)
  5. Booking Cancellation Workflow (80% confidence)
```

The generated flight booking agent searches real flights from the API:

```
You: I want to fly from SFO to NRT on 2026-04-01, 1 passenger, economy

Agent: I found 3 flights from SFO to Tokyo Narita on April 1st:

  1. Singapore Airlines SQ 752 — $974, 12h 30m, Airbus A330-300
  2. United Airlines UA 450 — $480, 14h 48m, Boeing 767-300ER
  3. United Airlines UA 574 — $442, 8h 23m, Airbus A350-900 (14 seats left!)

Which flight would you like to book?
```

## Architecture

```
sierra/
  cli.py          — Click-based CLI entry point
  walker.py       — File enumeration, filtering, token estimation
  discovery.py    — LLM client for workflow discovery
  validator.py    — Citation validation (file:line existence check)
  formatter.py    — Mermaid diagram generation + markdown output
  generator.py    — Agent code generation + post-processing pipeline
  schemas.py      — Pydantic models for structured workflow data
  prompts/        — System prompts for discovery and generation
```

The post-processing pipeline fixes three recurring LLM code generation bugs automatically:
- **Old model IDs** — replaces hallucinated `claude-3-*` with the current model
- **JavaScript literals** — converts `false`/`true`/`null` to Python `False`/`True`/`None`
- **Tool result format** — adds missing `"type": "tool_result"` fields

## Limitations

- **LLM accuracy varies** — Discovery quality depends on code structure. Well-organized codebases with clear business logic produce better results than deeply nested spaghetti code.
- **Token costs** — Each scan costs $0.50-$3.00 depending on repo size (Claude Sonnet pricing). Generation adds ~$0.50 per workflow.
- **Generated agent quality** — Agents are a starting point, not production-ready. Review and adapt the generated code for your use case.
- **Auth-protected endpoints** — When using `--app-url`, the generated tools need to handle authentication. Sierra includes auth endpoints it finds in the source code, but you may need to provide credentials.
- **Source code sent to API** — Your code is sent to the Anthropic API for analysis. Do not use on codebases you cannot share with a third-party API.

## License

MIT
