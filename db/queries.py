"""Load the named, bound SQL statements shared by services and database tests."""

from pathlib import Path
import re


def load_queries() -> dict[str, str]:
    sections = re.split(
        r"^-- name: ([A-Za-z0-9_]+)\s*$",
        Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"),
        flags=re.MULTILINE,
    )
    return dict(zip(sections[1::2], sections[2::2]))
