"""Bounds for every whole number a route takes, so a number SQLite can't
hold (2^63 or more, or below -2^63) is answered 422 and never reaches the
database (it was a 500). tests/test_bounds.py walks every route's numbers.

Kavita's ids are 32-bit (comics.KavitaId); these are Bookend's own rows.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Path
from pydantic import Field

BIGGEST = 2**63 - 1  # SQLite's largest whole number
# A moment in ms since 1970, up to the year 9999 (exact as a float, unlike BIGGEST).
LAST_MS = 253_402_300_799_999

RowId = Annotated[int, Path(ge=1, le=BIGGEST)]
WhenMs = Annotated[int, Field(ge=0, le=LAST_MS)]
