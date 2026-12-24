"""Metadata categories, so a user can choose what to remove.

Every metadata key reported by ``read_metadata`` belongs to exactly one category.
The classification is heuristic (keys come from exiftool and ffprobe, which use
hundreds of names), and anything unrecognised lands in ``other`` rather than
being hidden.
"""

import re

from metadata_remover.rules import RULES

LOCATION = "location"
DEVICE = "device"
DATES = "dates"
AUTHOR = "author"
SOFTWARE = "software"
DESCRIPTION = "description"
THUMBNAIL = "thumbnail"
OTHER = "other"

# Order matters: it is the order shown to the user.
CATEGORIES = tuple(RULES["categories"])

_STREAM_SUFFIX = re.compile(r"\s*\(stream \d+\)$")

_PATTERNS = tuple(
    (name, re.compile(pattern, re.I)) for name, pattern in RULES["categoryPatterns"]
)


def bare_key(key):
    """Strip the ``(stream N)`` suffix and any ``Group:`` prefix from a key."""
    key = _STREAM_SUFFIX.sub("", str(key))
    return key.rsplit(":", 1)[-1]


def classify_key(key):
    """Return the category a metadata key belongs to."""
    name = bare_key(key)
    return next((category for category, pattern in _PATTERNS if pattern.search(name)), OTHER)


def normalize_selection(selection):
    """Validate a list of category names. Returns a frozenset.

    ``None`` means "remove everything". Unknown names raise ``ValueError`` so a
    typo never silently leaves metadata in place.
    """
    if selection is None:
        return frozenset(CATEGORIES)
    chosen = {str(item).strip().lower() for item in selection if str(item).strip()}
    unknown = chosen - set(CATEGORIES)
    if unknown:
        raise ValueError(f"Unknown categories: {', '.join(sorted(unknown))}")
    if not chosen:
        raise ValueError("Select at least one category to remove.")
    return frozenset(chosen)
