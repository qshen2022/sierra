"""Agent code generation from discovered workflows."""

from __future__ import annotations

from pathlib import Path

import anthropic

from .schemas import Workflow
from .walker import SourceFile, format_files_for_prompt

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
) -> dict[str, str]:
    """Generate agent code for a workflow.

    Returns a dict of filename -> content for the generated files.
    """
    client = anthropic.Anthropic()
    system_prompt = _load_generation_prompt(framework)

    # Include relevant source files
    file_content = format_files_for_prompt(source_files)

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

    user_message += (
        f"\n### Source Code Context:\n\n{file_content}\n\n"
        f"Generate the following files:\n"
        f"1. `agent.py` — Main agent with system prompt, tool definitions, and conversation loop\n"
        f"2. `tools.py` — Tool function implementations\n"
        f"3. `workflow_spec.md` — Human-readable workflow specification\n"
        f"4. `test_agent.py` — Basic test with happy-path scenario\n\n"
        f"Return each file in this format:\n"
        f"--- FILE: filename ---\n"
        f"<file content>\n"
        f"--- END FILE ---\n"
    )

    response = client.messages.create(
        model=model,
        max_tokens=16384,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    )

    return _parse_file_blocks(response.content[0].text)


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
    dir_name = workflow_name.lower().replace(" ", "_").replace("/", "_")
    out = Path(output_dir) / dir_name
    out.mkdir(parents=True, exist_ok=True)

    for filename, content in files.items():
        (out / filename).write_text(content)

    return out
