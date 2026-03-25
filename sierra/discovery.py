"""LLM-powered workflow discovery using Claude API."""

from __future__ import annotations

import time
from pathlib import Path

import anthropic

from .schemas import DiscoveryResult
from .walker import SourceFile, format_files_for_prompt

PROMPT_PATH = Path(__file__).parent / "prompts" / "discovery.txt"
MAX_RETRIES = 5
RETRY_BACKOFF = 5.0  # seconds, doubles each retry


def _load_system_prompt() -> str:
    return PROMPT_PATH.read_text()


def discover_workflows(
    files: list[SourceFile],
    model: str = "claude-sonnet-4-20250514",
) -> DiscoveryResult:
    """Send source files to Claude and get workflow discovery results as JSON."""
    client = anthropic.Anthropic()
    system_prompt = _load_system_prompt()
    file_content = format_files_for_prompt(files)

    user_message = (
        "Analyze the following source code and identify all business workflows.\n\n"
        "Return your response as a JSON object with this exact structure:\n"
        '{"workflows": [{"name": "...", "description": "...", "confidence": 0.85, '
        '"entry_point": {"file": "...", "line": 1}, '
        '"steps": [{"name": "...", "file": "...", "line": 1, "description": "..."}], '
        '"decision_points": [{"condition": "...", "file": "...", "line": 1, "branches": ["..."]}]}]}\n\n'
        "Return ONLY valid JSON, no markdown code fences, no explanation.\n\n"
        f"{file_content}"
    )

    last_error: Exception | None = None
    for attempt in range(MAX_RETRIES):
        try:
            response = client.messages.create(
                model=model,
                max_tokens=16384,
                system=system_prompt,
                messages=[{"role": "user", "content": user_message}],
            )

            if not response.content or not hasattr(response.content[0], 'text'):
                if attempt < MAX_RETRIES - 1:
                    last_error = DiscoveryError("Empty or non-text response from API")
                    continue
                raise DiscoveryError("API returned empty or non-text response")

            text = response.content[0].text.strip()

            # Strip markdown code fences if present
            if text.startswith("```"):
                # Remove first line (```json or ```)
                text = text.split("\n", 1)[1] if "\n" in text else text[3:]
            if text.endswith("```"):
                text = text[:-3].strip()

            # Try to find JSON object in the response
            if not text.startswith("{"):
                start = text.find("{")
                if start != -1:
                    text = text[start:]

            try:
                result = DiscoveryResult.model_validate_json(text)
            except Exception as parse_err:
                if attempt < MAX_RETRIES - 1:
                    print(f"  Failed to parse response (attempt {attempt + 1}), retrying...")
                    last_error = parse_err
                    continue
                raise DiscoveryError(
                    f"Could not parse LLM response as valid JSON: {parse_err}"
                ) from parse_err
            return result

        except anthropic.AuthenticationError:
            raise AuthError(
                "Invalid ANTHROPIC_API_KEY. "
                "Set it via: export ANTHROPIC_API_KEY=sk-ant-..."
            )

        except anthropic.RateLimitError as e:
            wait = RETRY_BACKOFF * (2 ** attempt)
            print(f"  Rate limited. Retrying in {wait:.0f}s...")
            time.sleep(wait)
            last_error = e
            continue

        except (anthropic.APITimeoutError, anthropic.APIConnectionError) as e:
            wait = RETRY_BACKOFF * (2 ** attempt)
            print(f"  API error: {e}. Retrying in {wait:.0f}s...")
            time.sleep(wait)
            last_error = e
            continue

        except anthropic.BadRequestError as e:
            if "too long" in str(e).lower() or "token" in str(e).lower():
                raise ContextTooLongError(
                    "Input too long for model context. "
                    "Use --focus <path> to narrow the scan."
                ) from e
            raise

    if last_error:
        raise DiscoveryError(
            f"Failed after {MAX_RETRIES} retries: {last_error}"
        ) from last_error

    return DiscoveryResult(workflows=[])


class AuthError(Exception):
    pass


class ContextTooLongError(Exception):
    pass


class DiscoveryError(Exception):
    pass
