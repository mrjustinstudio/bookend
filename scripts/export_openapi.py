"""Write docs/openapi.json, the description of Bookend's API for other apps.

Run from the repo's top folder, with the server's packages installed:

    python scripts/export_openapi.py          # write the file
    python scripts/export_openapi.py --check  # fail if the file is out of date

Which routes it describes, and the words, live in backend/bookend/openapi.py.
The backend tests run the same check (tests/test_openapi.py).
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "openapi.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if docs/openapi.json is out of date")
    args = parser.parse_args()

    # Making the app reads settings; keep it away from a real data folder.
    os.environ.setdefault("BOOKEND_DATA_DIR", tempfile.mkdtemp(prefix="bookend-openapi-"))
    sys.path.insert(0, str(ROOT / "backend"))
    from bookend.main import create_app
    from bookend.openapi import public_spec, render

    text = render(public_spec(create_app()))
    if args.check:
        current = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
        if current != json.loads(text):
            print("docs/openapi.json is out of date. Run: python scripts/export_openapi.py", file=sys.stderr)
            return 1
        print("docs/openapi.json is up to date.")
        return 0
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote docs/openapi.json ({len(json.loads(text)['paths'])} paths).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
