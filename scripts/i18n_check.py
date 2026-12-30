"""Lists the words each server translation file (backend/bookend/locales/*.json)
is missing or no longer needs. With --write LANG, adds LANG's missing words
(empty, so they stay English until filled in) and drops ones the code
doesn't use.

    .venv/Scripts/python.exe scripts/i18n_check.py
    .venv/Scripts/python.exe scripts/i18n_check.py --write es
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

TOP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOP / "backend"))

from bookend.words import LOCALES, keys_in_code


def main(argv: list[str]) -> int:
    used = sorted(keys_in_code())
    if "--list" in argv:
        print("\n".join(used))
        return 0
    only = argv[argv.index("--write") + 1] if "--write" in argv else None
    files = sorted(
        {p.stem for p in LOCALES.glob("*.json")} | ({only} if only else set())
    )
    print(f"{len(used)} words in the server's code.")
    for lang in files:
        path = LOCALES / f"{lang}.json"
        words = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        missing = [
            k
            for k in used
            if not words.get(k)
            or (isinstance(words[k], dict) and not words[k].get("other"))
        ]
        stale = [k for k in words if k not in used]
        print(f"{lang}: {len(missing)} missing, {len(stale)} no longer used")
        if lang == only:
            out = {
                k: words.get(k, {"one": "", "other": ""} if "|" in k else "")
                for k in used
            }
            LOCALES.mkdir(exist_ok=True)
            path.write_text(
                json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
