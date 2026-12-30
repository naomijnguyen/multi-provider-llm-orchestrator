# Copied from the shared library. Make changes there, not here.
"""Rerun the measures over a saved results CSV, without calling any model again."""

from __future__ import annotations

import csv
import os
from collections.abc import Callable, Collection


def recompute(
    path: str,
    measure: Callable[[str, str], dict],
    protected_columns: Collection[str] = ("is_error",),
) -> tuple[int, int]:
    """Update the CSV in place. Returns (rows, changed cells).

    Protected columns are never changed. By default that is is_error, which can
    hold provider errors that the text does not show. Pass () to recalculate it.
    """
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        fields = reader.fieldnames or []
        rows = list(reader)

    changed = 0
    for row in rows:
        for key, value in measure(row["response"], row["model"]).items():
            # Columns missing from an older file are skipped, not added.
            if key not in protected_columns and key in fields and str(value) != row[key]:
                row[key] = value
                changed += 1

    # Write a new file first, so an interruption can't leave half a CSV behind.
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)
    return len(rows), changed
