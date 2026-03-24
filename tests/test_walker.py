"""Tests for the file walker module."""

import os
import tempfile
from pathlib import Path

import pytest

from sierra.walker import EmptyRepoError, enumerate_files, select_files


@pytest.fixture
def sample_repo(tmp_path):
    """Create a sample repo structure for testing."""
    # Business logic files
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "service.py").write_text(
        "class OrderService:\n    def create_order(self):\n        pass\n"
    )
    (tmp_path / "app" / "models.py").write_text(
        "class Order:\n    status: str\n"
    )

    # Test files (should be filtered)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_service.py").write_text("def test_create(): pass\n")

    # Config files (should be filtered)
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'test'\n")

    # Node modules (should be skipped entirely)
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "junk.js").write_text("module.exports = {}")

    # Binary file (should be skipped)
    (tmp_path / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    return tmp_path


def test_enumerate_finds_source_files(sample_repo):
    files = enumerate_files(str(sample_repo))
    paths = {f.path for f in files}
    assert "app/service.py" in paths
    assert "app/models.py" in paths


def test_enumerate_skips_node_modules(sample_repo):
    files = enumerate_files(str(sample_repo))
    paths = {f.path for f in files}
    assert not any("node_modules" in p for p in paths)


def test_enumerate_skips_binary_files(sample_repo):
    files = enumerate_files(str(sample_repo))
    paths = {f.path for f in files}
    assert not any(p.endswith(".png") for p in paths)


def test_enumerate_empty_repo(tmp_path):
    with pytest.raises(EmptyRepoError):
        enumerate_files(str(tmp_path))


def test_enumerate_invalid_path():
    with pytest.raises(FileNotFoundError):
        enumerate_files("/nonexistent/path")


def test_enumerate_with_focus(sample_repo):
    files = enumerate_files(str(sample_repo), focus="app")
    paths = {f.path for f in files}
    assert all(p.startswith("app/") for p in paths)


def test_select_files_separates_tests(sample_repo):
    files = enumerate_files(str(sample_repo))
    selected, truncated = select_files(files)
    paths = {f.path for f in selected}
    # Test files should be excluded from selected
    assert not any("test_" in p for p in paths)
    assert not truncated


def test_select_files_not_truncated_for_small_repo(sample_repo):
    files = enumerate_files(str(sample_repo))
    selected, truncated = select_files(files)
    assert not truncated
