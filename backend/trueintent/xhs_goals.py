"""Shared vocabulary for diagnostics, reader tasks and observed outcomes."""

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .preflight import normalize

_catalog = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf8"))
GOALS: dict[str, str] = _catalog["goals"]
ENTRIES: dict[str, str] = _catalog["entries"]
Goal = Literal[
    "general",
    "save",
    "comment",
    "consult",
    "open",
    "share",
    "follow",
    "consider",
    "book",
    "visit",
    "buy",
    "reach",
    "understand",
    "awareness",
]
Entry = Literal["unknown", "feed", "search", "profile", "other"]


class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version: Literal[2] = 2
    objective: Goal = "general"
    entry: Entry = "unknown"
    guard: Goal | None = None
    intent: str = Field(default="", max_length=240)
    concern: str = Field(default="", max_length=160)
    query: str = Field(default="", max_length=100)

    @model_validator(mode="after")
    def check_pair(self):
        if self.guard and self.guard in {self.objective, "general"}:
            raise ValueError("guard_conflict")
        if self.query and self.entry != "search":
            raise ValueError("query_requires_search")
        return self


def keyword_present(word: str, text: str) -> bool:
    """Allow CJK/model-number spacing, preserving decimal and numeric boundaries."""

    def compact(s):
        return re.sub(r"(?<=[\u3400-\u9fffA-Za-z])[ \t]+(?=\d)", "", normalize(s))

    token = compact(word)
    if not token:
        return False
    prefix = r"(?<!\d)(?<!\d\.)" if token[0].isdigit() else ""
    suffix = r"(?!\d|\.\d)" if token[-1].isdigit() else ""
    return re.search(prefix + re.escape(token) + suffix, compact(text)) is not None
