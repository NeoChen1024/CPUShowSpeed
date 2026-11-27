"""Model-specific page adapters used by the shared OCR pipeline."""

import re
from math import ceil

from cpushowspeed.documents import chandra, infinity

BACKENDS = {"chandra": chandra, "infinity": infinity}

# No page holds this many identical rows, and no line of a page this many identical characters. A response still being received
# that already ends in such a run is a loop, so its generation is stopped instead of running to the token limit.
MAX_REPEATS = 150
MIN_RUN_CHARS = 1000
# Text that is not table rows or list items loops with a longer unit: whole paragraphs repeated until the token limit.
MAX_TEXT_REPEATS = 8
MIN_TEXT_RUN_CHARS = 4000
MAX_UNIT_CHARS = 2000


def detect_backend(model: str) -> str:
    """Match model-family tokens, ignoring repository paths and arbitrary suffixes."""
    name = model.strip().rstrip("/").rsplit("/", 1)[-1].casefold()
    patterns = {
        "chandra": r"(?<![a-z0-9])chandra(?![a-z0-9])",
        "infinity": r"(?<![a-z0-9])infinity[-_. ]+parser[-_. ]*2[-_. ]+flash(?![a-z0-9])",
    }
    matches = [backend for backend, pattern in patterns.items() if re.search(pattern, name)]
    if len(matches) != 1:
        raise ValueError(f"cannot unambiguously detect OCR backend from model {model!r}; specify --backend chandra|infinity")
    return matches[0]


def runaway(text: str) -> bool:
    """Tell whether a response still being received already ends in a loop, so the rest need not be generated.

    Only a run longer than a page can hold counts, because the response may yet finish. A loop this misses runs to the token
    limit and is retried as truncated, as before; a finished response is still judged by the adapter's ``has_repeat``.
    """
    for size in range(1, min(MAX_UNIT_CHARS, len(text) // MAX_TEXT_REPEATS) + 1):
        unit = text[-size:]
        if not text.endswith(unit, 0, len(text) - size):
            continue
        repeats = max(MAX_REPEATS, ceil(MIN_RUN_CHARS / size))
        if "</tr>" not in unit and "</li>" not in unit:
            repeats = min(repeats, max(MAX_TEXT_REPEATS, ceil(MIN_TEXT_RUN_CHARS / size)))
        if text.endswith(unit * repeats):
            return True
    return False


class LayoutError(ValueError):
    """A model response that needs another inference attempt."""


def get_backend(name: str):
    return BACKENDS[name]


def sampling(name: str, attempts: int) -> dict:
    adapter = get_backend(name)
    return {"temperature": min(0.2 * attempts, 0.8), "top_p": adapter.TOP_P[bool(attempts)]}


def compatible_settings(stored: dict, current: dict) -> bool:
    """Allow verified Chandra 0.2.0 runs to resume without rewriting their provenance."""
    previous = dict(stored)
    if "backend" not in previous and previous.get("chandra_version") == "0.2.0":
        previous.pop("chandra_version")
        previous.update(backend="chandra", adapter_version=1)
    return previous == current
