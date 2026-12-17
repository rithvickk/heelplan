"""Build the static GitHub Pages demo into ``_site/``.

    python scripts/build_site.py

Output: index.html (the normal web UI plus the Pyodide loader), the heelplan wheel,
data.zip, and manifest.json. Serve it with ``python -m http.server -d _site`` to try it
locally. The Pages workflow (.github/workflows/pages.yml) runs this on every push to main.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "_site"

LOADER = """<link rel="stylesheet" href="demo.css">
<script src="pyodide-backend.js"></script>
</head>"""


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir()

    subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "-q", "-w", str(OUT), str(ROOT)],
        check=True,
    )
    wheel = next(OUT.glob("heelplan-*.whl")).name

    # One zip instead of ~200 JSON files: a single download, unpacked by Pyodide.
    shutil.make_archive(str(OUT / "data"), "zip", root_dir=ROOT / "data")

    html = (ROOT / "src/heelplan/web/index.html").read_text(encoding="utf-8")
    if html.count("</head>") != 1:
        raise SystemExit("index.html must contain exactly one </head>")
    (OUT / "index.html").write_text(html.replace("</head>", LOADER), encoding="utf-8")
    for asset in (ROOT / "site").iterdir():
        shutil.copy(asset, OUT / asset.name)
    (OUT / "manifest.json").write_text(json.dumps({"wheel": wheel, "data": "data.zip"}, indent=2))
    (OUT / ".nojekyll").write_text("")  # serve files as-is, no Jekyll processing
    size_kb = (OUT / "data.zip").stat().st_size // 1024
    print(f"Built {OUT} with {wheel} and data.zip ({size_kb} KB)")


if __name__ == "__main__":
    main()
