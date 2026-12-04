"""Checks what `python -m build` left in dist/: the files PyPI would publish, and nothing else.

Run after `python -m build`. Exits with an error listing every problem found.
"""

from __future__ import annotations

import re
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
VERSION = re.search(r'__version__ = "([^"]+)"', (ROOT / "src/hermaily/_version.py").read_text()).group(1)  # type: ignore[union-attr]

MODULES = ["__init__.py", "_version.py", "client.py", "errors.py", "types.py", "webhooks.py", "py.typed"]


def main() -> int:
    problems: list[str] = []
    wheels = list(DIST.glob(f"hermaily-{VERSION}-py3-none-any.whl"))
    sdists = list(DIST.glob(f"hermaily-{VERSION}.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        print(f"Expected one wheel and one sdist of version {VERSION} in dist/, found {wheels} {sdists}")
        return 1

    with zipfile.ZipFile(wheels[0]) as whl:
        names = set(whl.namelist())
    for module in MODULES:
        if f"hermaily/{module}" not in names:
            problems.append(f"wheel lacks hermaily/{module}")
    if f"hermaily-{VERSION}.dist-info/licenses/LICENSE" not in names:
        problems.append("wheel lacks the LICENSE")
    stray = [n for n in names if not (n.startswith(("hermaily/", f"hermaily-{VERSION}.dist-info/")))]
    if stray:
        problems.append(f"wheel has unexpected files: {sorted(stray)}")

    prefix = f"hermaily-{VERSION}/"
    with tarfile.open(sdists[0]) as sdist:
        files = {m.name.removeprefix(prefix) for m in sdist.getmembers() if m.isfile()}
    for required in [
        "pyproject.toml",
        "README.md",
        "README.es.md",
        "CHANGELOG.md",
        "LICENSE",
        "tests/fixtures/delivery.json",
        "tests/test_webhooks.py",
    ]:
        if required not in files:
            problems.append(f"sdist lacks {required}")
    for module in MODULES:
        if f"src/hermaily/{module}" not in files:
            problems.append(f"sdist lacks src/hermaily/{module}")
    leaked = [f for f in files if f.startswith((".venv", ".github", "dist/")) or "__pycache__" in f]
    if leaked:
        problems.append(f"sdist has files that should not be published: {sorted(leaked)}")

    for p in problems:
        print(f"check_dist: {p}")
    if not problems:
        print(f"check_dist: {wheels[0].name} and {sdists[0].name} look right ({len(names)} and {len(files)} files).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
