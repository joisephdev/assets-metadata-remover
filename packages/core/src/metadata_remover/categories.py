"""Metadata categories, so a user can choose what to remove.

Every metadata key reported by ``read_metadata`` belongs to exactly one category.
The classification is heuristic (keys come from exiftool and ffprobe, which use
hundreds of names), and anything unrecognised lands in ``other`` rather than
being hidden.
"""

import re

LOCATION = "location"
DEVICE = "device"
DATES = "dates"
AUTHOR = "author"
SOFTWARE = "software"
DESCRIPTION = "description"
THUMBNAIL = "thumbnail"
OTHER = "other"

# Order matters: it is the order shown to the user.
CATEGORIES = (LOCATION, DEVICE, DATES, AUTHOR, SOFTWARE, DESCRIPTION, THUMBNAIL, OTHER)

_STREAM_SUFFIX = re.compile(r"\s*\(stream \d+\)$")

_THUMBNAIL = re.compile(r"(thumbnail|preview|jpgfromraw|otherimage|photoshopthumbnail)", re.I)
_LOCATION = re.compile(
    r"^(gps|location|city$|state$|country|province|sub-?location|"
    r"com\.apple\.quicktime\.location|xmp-?iptcext:location)",
    re.I,
)
_DATES = re.compile(r"(date|time|timezone|offset)", re.I)
_DEVICE = re.compile(
    r"^(make|model|lens|serialnumber|bodyserialnumber|cameraserialnumber|"
    r"internalserialnumber|hostcomputer|devicemanufacturer|devicemodel|"
    r"exposure|fnumber|aperture|shutterspeed|iso$|isospeed|focal|flash|"
    r"whitebalance|metering|sensing|scene|subjectdistance|digitalzoom|"
    r"brightness|contrast|saturation|sharpness|gain|lightsource|maxaperture|"
    r"com\.apple\.quicktime\.(make|model)|manufacturer|android)",
    re.I,
)
_AUTHOR = re.compile(
    r"^(artist|author|creator$|copyright|rights|ownername|by-?line|credit|source$|"
    r"writer|contact|publisher|album_artist|composer|usageterms|"
    r"xpauthor|attributionname|licen[sc]e)",
    re.I,
)
_SOFTWARE = re.compile(
    r"^(software|processingsoftware|creatortool|historysoftwareagent|history|"
    r"derivedfrom|documentid|instanceid|originaldocumentid|xmptoolkit|"
    r"encoder|encoded_by|producer|application|encodingsettings|"
    r"com\.apple\.quicktime\.software)",
    re.I,
)
_DESCRIPTION = re.compile(
    r"^(imagedescription|description|title|comment|usercomment|caption|keywords|"
    r"subject|headline|xp(comment|title|keywords|subject)|label|rating|"
    r"synopsis|genre|show|episode|network|lyrics|category|instructions)",
    re.I,
)


def bare_key(key):
    """Strip the ``(stream N)`` suffix and any ``Group:`` prefix from a key."""
    key = _STREAM_SUFFIX.sub("", str(key))
    return key.rsplit(":", 1)[-1]


def classify_key(key):
    """Return the category a metadata key belongs to."""
    name = bare_key(key)
    # Thumbnails first: "ThumbnailOffset" must not fall into "dates" or "other".
    if _THUMBNAIL.search(name):
        return THUMBNAIL
    # Location before dates: "GPSDateStamp" is part of the GPS block.
    if _LOCATION.search(name):
        return LOCATION
    # Device before dates: "ExposureTime" and "SubjectDistance" are camera settings
    # that merely contain the word "time"/"date".
    if _DEVICE.search(name):
        return DEVICE
    if _DATES.search(name):
        return DATES
    if _SOFTWARE.search(name):
        return SOFTWARE
    if _AUTHOR.search(name):
        return AUTHOR
    if _DESCRIPTION.search(name):
        return DESCRIPTION
    return OTHER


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
