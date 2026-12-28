"""Translate MDView interface strings only. Never pass conversation or document text here."""
from functools import cache
import json
from pathlib import Path
from workspace import store


def current():
    return "ko" if store.settings().get("language") == "ko" else "en"


@cache
def catalog(code):
    if code != "ko":
        return {}
    return json.loads((Path(__file__).resolve().parents[2] / "frontend/locale/ko.json").read_text(encoding="utf-8"))


def text(key, *args):
    return catalog(current()).get(key, key).format(*args) if args else catalog(current()).get(key, key)
