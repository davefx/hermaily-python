"""The Python examples of both READMEs are valid code, and both READMEs document the same API."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

import hermaily

ROOT = Path(__file__).resolve().parent.parent
READMES = ["README.md", "README.es.md"]
BLOCK = re.compile(r"```python\n(.*?)```", re.DOTALL)


@pytest.mark.parametrize("name", READMES)
def test_every_python_example_parses(name: str) -> None:
    blocks = BLOCK.findall((ROOT / name).read_text(encoding="utf-8"))
    assert len(blocks) >= 10
    for block in blocks:
        ast.parse(block)


@pytest.mark.parametrize("name", READMES)
def test_the_readme_imports_only_what_the_package_exports(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    for imported in re.findall(r"^from hermaily import (.+)$", text, re.MULTILINE):
        for symbol in imported.split(","):
            assert symbol.strip() in hermaily.__all__, symbol


def test_both_readmes_have_the_same_examples_structure() -> None:
    en, es = ((ROOT / n).read_text(encoding="utf-8") for n in READMES)
    assert len(BLOCK.findall(en)) == len(BLOCK.findall(es))
    for needle in ["smtp.hermaily.com", "EMAIL_PORT = 587", '"apikey"', "csrf_exempt", "FastAPI", "Flask"]:
        assert needle in en
        assert needle in es
