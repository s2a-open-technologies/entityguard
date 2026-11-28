import re
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.version import get_version  # noqa: E402


def test_version_matches_pyproject():
    root = Path(__file__).resolve().parents[1]
    expected = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    assert get_version() == expected
    assert re.fullmatch(r"\d+\.\d+\.\d+.*", expected)
