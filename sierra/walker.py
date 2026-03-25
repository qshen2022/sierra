"""File walker: enumerate, filter, and concatenate source files from a repo."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import tiktoken

SKIP_DIRS: set[str] = {
    ".git", "node_modules", "__pycache__", "vendor", "dist", "build",
    ".venv", "venv", ".tox", "coverage", ".next", ".nuxt", "target",
    "bin", "obj", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    ".egg-info", ".eggs", "__pypackages__", ".svn", ".hg",
}

SKIP_EXTENSIONS: set[str] = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg", ".webp", ".bmp",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".zip", ".tar", ".gz", ".bz2", ".7z", ".rar",
    ".exe", ".dll", ".so", ".dylib", ".bin",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx",
    ".lock", ".min.js", ".min.css", ".map",
    ".pyc", ".pyo", ".class", ".o", ".obj",
    ".sqlite", ".db", ".sqlite3", ".db-shm", ".db-wal", ".db-journal",
    ".mp3", ".mp4", ".wav", ".avi", ".mov",
    ".css", ".md",  # skip stylesheets and docs for workflow discovery
}

SKIP_FILENAMES: set[str] = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
    "Gemfile.lock", "Cargo.lock", "poetry.lock",
    "README.md", "CHANGELOG.md", "LICENSE",
}

TEST_DIR_NAMES: set[str] = {"tests", "test", "spec", "__tests__", "e2e", "cypress"}

TEST_FILE_PATTERNS: tuple[str, ...] = (
    "test_", "_test.", ".test.", ".spec.",
)

CONFIG_PATTERNS: tuple[str, ...] = (
    "migrations/", "migrate/", "alembic/",
    ".github/", ".circleci/", ".gitlab-ci",
    "Dockerfile", "docker-compose",
    ".eslintrc", ".prettierrc", "tsconfig",
    "webpack.config", "vite.config", "rollup.config",
    "jest.config", "vitest.config", "pytest.ini",
    "setup.cfg", "setup.py", "pyproject.toml",
    "package.json", "Cargo.toml", "go.mod",
    "Makefile", "Rakefile", "Gemfile",
    "seed.ts", "seed.py", "seed.js", "seeds/",
)

TOKEN_BUDGET = 180_000  # Leave room for system prompt + output
MAX_FILE_SIZE = 1_000_000  # 1MB per file — skip larger files


@dataclass
class SourceFile:
    path: str  # Relative to repo root
    content: str
    token_count: int


def _is_test_or_config(rel_path: str) -> bool:
    lower = rel_path.lower()
    parts = lower.replace("\\", "/").split("/")

    # Check if any directory segment is a test directory
    for part in parts[:-1]:  # exclude filename
        if part in TEST_DIR_NAMES:
            return True

    # Check if the filename matches test patterns
    filename = parts[-1] if parts else ""
    for pattern in TEST_FILE_PATTERNS:
        if pattern in filename:
            return True

    for pattern in CONFIG_PATTERNS:
        if pattern in lower:
            return True
    return False


def _estimate_tokens(text: str, encoder: tiktoken.Encoding) -> int:
    return len(encoder.encode(text, disallowed_special=()))


def enumerate_files(repo_path: str, focus: str | None = None) -> list[SourceFile]:
    """Walk the repo and return source files, filtered and sorted by relevance."""
    root = Path(repo_path).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Not a directory: {repo_path}")

    encoder = tiktoken.get_encoding("cl100k_base")
    files: list[SourceFile] = []
    warnings: list[str] = []

    scan_root = root / focus if focus else root

    for dirpath, dirnames, filenames in os.walk(scan_root, followlinks=False):
        # Skip junk directories (modifies dirnames in-place)
        dirnames[:] = [
            d for d in dirnames
            if d not in SKIP_DIRS and not d.startswith(".")
        ]

        for filename in filenames:
            filepath = Path(dirpath) / filename
            ext = filepath.suffix.lower()

            if ext in SKIP_EXTENSIONS:
                continue
            if filename in SKIP_FILENAMES:
                continue

            rel_path = str(filepath.relative_to(root))

            # Skip large files and symlinks
            try:
                if filepath.is_symlink():
                    continue
                if filepath.stat().st_size > MAX_FILE_SIZE:
                    warnings.append(f"Skipped (>1MB): {rel_path}")
                    continue
            except OSError:
                continue

            try:
                content = filepath.read_text(encoding="utf-8", errors="ignore")
            except PermissionError:
                warnings.append(f"Skipped (permission denied): {rel_path}")
                continue
            except OSError as e:
                warnings.append(f"Skipped ({e}): {rel_path}")
                continue

            # Skip empty files
            if not content.strip():
                continue

            token_count = _estimate_tokens(content, encoder)
            files.append(SourceFile(path=rel_path, content=content, token_count=token_count))

    if warnings:
        for w in warnings:
            print(f"  Warning: {w}")

    if not files:
        raise EmptyRepoError(f"No source files found in {repo_path}")

    return files


def select_files(files: list[SourceFile]) -> tuple[list[SourceFile], bool]:
    """Select files within the token budget. Returns (selected, was_truncated)."""
    # Separate business logic from tests/config
    business: list[SourceFile] = []
    other: list[SourceFile] = []

    for f in files:
        if _is_test_or_config(f.path):
            other.append(f)
        else:
            business.append(f)

    # Sort business files by token count (smaller files first = more files in context)
    business.sort(key=lambda f: f.token_count)

    total_tokens = sum(f.token_count for f in business)
    if total_tokens <= TOKEN_BUDGET:
        return business, False

    # Over budget: take files until we hit the limit
    selected: list[SourceFile] = []
    running_total = 0
    for f in business:
        if running_total + f.token_count > TOKEN_BUDGET:
            break
        selected.append(f)
        running_total += f.token_count

    return selected, True


def format_files_for_prompt(files: list[SourceFile]) -> str:
    """Concatenate files into a single string for the LLM prompt."""
    parts: list[str] = []
    for f in files:
        parts.append(f"--- FILE: {f.path} ---\n{f.content}\n")
    return "\n".join(parts)


class EmptyRepoError(Exception):
    pass
