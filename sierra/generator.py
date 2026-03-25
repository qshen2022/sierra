"""Agent code generation from discovered workflows."""

from __future__ import annotations

import re
import time
from pathlib import Path

import anthropic

from .schemas import Workflow
from .walker import SourceFile, format_files_for_prompt

MAX_RETRIES = 5
RETRY_BACKOFF = 5.0

FRAMEWORK_PROMPTS = {
    "claude": "gen_claude.txt",
    "openai": "gen_openai.txt",
    "langgraph": "gen_langgraph.txt",
}

PROMPTS_DIR = Path(__file__).parent / "prompts"


def _load_generation_prompt(framework: str) -> str:
    prompt_file = PROMPTS_DIR / FRAMEWORK_PROMPTS.get(framework, "gen_claude.txt")
    if not prompt_file.exists():
        raise ValueError(
            f"No prompt template for framework '{framework}'. "
            f"Available: {', '.join(FRAMEWORK_PROMPTS)}"
        )
    return prompt_file.read_text()


def generate_agent(
    workflow: Workflow,
    source_files: list[SourceFile],
    framework: str = "claude",
    model: str = "claude-sonnet-4-20250514",
    app_url: str | None = None,
) -> dict[str, str]:
    """Generate agent code for a workflow.

    Returns a dict of filename -> content for the generated files.
    If app_url is provided, generates tools that interact with the running app.
    Otherwise, generates standalone mock tools.
    """
    client = anthropic.Anthropic()
    system_prompt = _load_generation_prompt(framework)

    # Include files referenced by this workflow + API route/service files
    referenced_files = set()
    referenced_files.add(workflow.entry_point.file)
    for step in workflow.steps:
        referenced_files.add(step.file)
    for dp in workflow.decision_points:
        referenced_files.add(dp.file)

    # Also include API routes, services, and action files — the LLM needs these
    # to know what endpoints exist for live integration
    api_patterns = ("route", "routes/", "api/", "services/", "actions/")

    relevant = []
    api_files = []
    for f in source_files:
        if f.path in referenced_files:
            relevant.append(f)
        elif app_url and any(p in f.path.lower() for p in api_patterns):
            api_files.append(f)

    # Add API files (prioritize smaller ones to fit in context)
    api_files.sort(key=lambda f: f.token_count)
    relevant.extend(api_files)

    if not relevant:
        relevant = source_files[:5]

    file_content = format_files_for_prompt(relevant)

    user_message = (
        f"Generate a complete, runnable AI agent that implements the following "
        f"workflow as a conversational experience.\n\n"
        f"## Workflow: {workflow.name}\n\n"
        f"{workflow.description}\n\n"
        f"### Steps:\n"
    )
    for i, step in enumerate(workflow.steps, 1):
        user_message += f"{i}. **{step.name}** ({step.file}:{step.line}): {step.description}\n"

    if workflow.decision_points:
        user_message += "\n### Decision Points:\n"
        for dp in workflow.decision_points:
            branches = ", ".join(dp.branches)
            user_message += f"- `{dp.condition}` -> [{branches}]\n"

    user_message += f"\n### Source Code Context:\n\n{file_content}\n\n"

    if app_url:
        user_message += (
            f"## CRITICAL: Live Integration Mode\n\n"
            f"The application is running at: {app_url}\n\n"
            f"The tools in `tools.py` MUST interact with the REAL running application.\n\n"
            f"RULES:\n"
            f"- Study the API route files in the source code to find the EXACT endpoints, "
            f"HTTP methods, request/response formats, and required headers.\n"
            f"- Use `httpx` to make real HTTP requests.\n"
            f"- Make BASE_URL configurable: `BASE_URL = os.getenv('APP_URL', '{app_url}')`\n"
            f"- If an endpoint requires authentication, include a login/auth flow in tools — "
            f"call the auth endpoint first to get a token, then pass it in subsequent requests.\n"
            f"- Include a search/list tool if the API has search endpoints — users don't have IDs memorized.\n"
            f"- DO NOT use mock data. DO NOT simulate responses. Every tool must make a real HTTP call.\n"
            f"- DO NOT invent API endpoints that don't exist in the source code.\n"
            f"- Handle real error responses (400, 401, 404, 500).\n\n"
        )
    else:
        user_message += (
            f"## Standalone Mode\n\n"
            f"No running application URL was provided. Generate tools with realistic "
            f"mock data that demonstrates the workflow. Include a note in workflow_spec.md "
            f"that users can re-run with --app-url to generate live-integrated tools.\n\n"
        )

    user_message += (
        f"Generate the following files:\n"
        f"1. `agent.py` — Main agent with system prompt, tool definitions, and conversation loop\n"
        f"2. `tools.py` — Tool function implementations"
    )
    if app_url:
        user_message += f" (using httpx to call {app_url})\n"
    else:
        user_message += " (mock implementations)\n"
    user_message += (
        f"3. `workflow_spec.md` — Human-readable workflow specification\n"
        f"4. `test_agent.py` — Basic test with happy-path scenario\n\n"
        f"Return each file in this format:\n"
        f"--- FILE: filename ---\n"
        f"<file content>\n"
        f"--- END FILE ---\n"
    )

    for attempt in range(MAX_RETRIES):
        try:
            response = client.messages.create(
                model=model,
                max_tokens=16384,
                system=system_prompt,
                messages=[{"role": "user", "content": user_message}],
            )

            if not response.content or not hasattr(response.content[0], 'text'):
                raise GenerationError("API returned empty or non-text response")

            files = _parse_file_blocks(response.content[0].text)
            # Post-process: fix common LLM generation bugs
            files = _fix_model_ids(files, model)
            files = _fix_js_literals(files)
            files = _fix_tool_result_format(files)
            return files

        except anthropic.RateLimitError:
            wait = RETRY_BACKOFF * (2 ** attempt)
            print(f"    Rate limited. Retrying in {wait:.0f}s...")
            time.sleep(wait)
            continue
        except (anthropic.APITimeoutError, anthropic.APIConnectionError) as e:
            wait = RETRY_BACKOFF * (2 ** attempt)
            print(f"    API error: {e}. Retrying in {wait:.0f}s...")
            time.sleep(wait)
            continue

    raise GenerationError(f"Failed after {MAX_RETRIES} retries")


class GenerationError(Exception):
    pass


_OLD_MODEL_PATTERNS = [
    "claude-3-5-sonnet-20241022",
    "claude-3-5-sonnet-20240620",
    "claude-3-sonnet-20240229",
    "claude-3-haiku-20240307",
    "claude-3-opus-20240229",
    "claude-3-5-haiku-20241022",
]


def _fix_model_ids(files: dict[str, str], correct_model: str) -> dict[str, str]:
    """Replace any hallucinated old model IDs with the correct one."""
    fixed = {}
    for name, content in files.items():
        for old in _OLD_MODEL_PATTERNS:
            content = content.replace(old, correct_model)
        fixed[name] = content
    return fixed


def _fix_tool_result_format(files: dict[str, str]) -> dict[str, str]:
    """Fix missing 'type: tool_result' in tool result dicts.

    The LLM often generates tool_results.append({"tool_use_id": ..., "content": ...})
    but forgets the required "type": "tool_result" field.
    """
    fixed = {}
    for name, content in files.items():
        if name.endswith(".py") and "tool_use_id" in content:
            # Add "type": "tool_result" before "tool_use_id" if missing
            content = content.replace(
                '"tool_use_id"',
                '"type": "tool_result", "tool_use_id"',
            )
            # Avoid double-insertion if it was already there
            content = content.replace(
                '"type": "tool_result", "type": "tool_result"',
                '"type": "tool_result"',
            )
        fixed[name] = content
    return fixed


def _fix_js_literals(files: dict[str, str]) -> dict[str, str]:
    """Fix JavaScript-style literals in generated Python code (false→False, true→True, null→None)."""
    import re
    fixed = {}
    for name, content in files.items():
        if name.endswith(".py"):
            # Only replace bare false/true/null that aren't inside strings
            # Simple approach: replace lines where these appear as values in dict literals
            content = re.sub(r':\s+false\b', ': False', content)
            content = re.sub(r':\s+true\b', ': True', content)
            content = re.sub(r':\s+null\b', ': None', content)
            content = re.sub(r'=\s+false\b', '= False', content)
            content = re.sub(r'=\s+true\b', '= True', content)
            content = re.sub(r'=\s+null\b', '= None', content)
        fixed[name] = content
    return fixed


def _parse_file_blocks(text: str) -> dict[str, str]:
    """Parse --- FILE: name --- ... --- END FILE --- blocks from LLM output."""
    files: dict[str, str] = {}
    lines = text.split("\n")
    current_file: str | None = None
    current_content: list[str] = []

    for line in lines:
        if line.startswith("--- FILE:") and line.endswith("---"):
            if current_file:
                files[current_file] = "\n".join(current_content).strip()
            current_file = line.replace("--- FILE:", "").replace("---", "").strip()
            current_content = []
        elif line.strip() == "--- END FILE ---":
            if current_file:
                files[current_file] = "\n".join(current_content).strip()
            current_file = None
            current_content = []
        elif current_file is not None:
            current_content.append(line)

    # Handle case where last file block has no END marker
    if current_file:
        files[current_file] = "\n".join(current_content).strip()

    return files


def write_agent_output(
    files: dict[str, str],
    workflow_name: str,
    output_dir: str,
) -> Path:
    """Write generated agent files to disk."""
    # Sanitize workflow name for directory
    dir_name = re.sub(r'[^a-zA-Z0-9_-]', '_', workflow_name.lower())
    out = Path(output_dir).resolve() / dir_name
    out.mkdir(parents=True, exist_ok=True)

    for filename, content in files.items():
        # Prevent path traversal from LLM-controlled filenames
        safe_name = Path(filename).name  # strip any directory components
        if not safe_name or safe_name.startswith("."):
            continue
        target = (out / safe_name).resolve()
        if not str(target).startswith(str(out)):
            continue  # reject paths that escape output dir
        target.write_text(content)

    return out
