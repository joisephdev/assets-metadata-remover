"""The web (Python core) and the npm CLI (Node) must behave the same.

Both read and clean the same files here. A change made on one side only fails
this test. The CLI lives in https://github.com/synapsync/ghostfile; this checks
the published package. Needs node, exiftool, ffmpeg and
`npm install --prefix tests/parity ghostfile@latest` (or GHOSTFILE_DIR pointing
at a checkout with its dependencies installed).
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from metadata_remover.categories import CATEGORIES
from metadata_remover.cleaner import clean_asset
from metadata_remover.metadata import extract_gps_location, read_metadata
from metadata_remover.utils import IMAGE_EXTS, VIDEO_EXTS, category_for_suffix, check_tools

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = Path(os.environ.get("GHOSTFILE_DIR", ROOT / "tests/parity/node_modules/ghostfile"))
CLI = PACKAGE / "bin/ghostfile.js"

# Each side ships its own exiftool, which stamps its version into rewritten XMP.
VOLATILE = {"XMPToolkit"}

SELECTIONS = [None, *([name] for name in CATEGORIES), ["location", "device", "dates"]]


def run(*command):
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def ghostfile(*args):
    return json.loads(run("node", str(CLI), *args, "--json"))[0]


def comparable(metadata):
    return {key: value for key, value in metadata.items() if key not in VOLATILE}


def node_read(path):
    result = ghostfile("read", str(path))
    return comparable({field["key"]: field["value"] for field in result["fields"]}), result


def make_image(path):
    run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=1",
        "-frames:v", "1", str(path))
    run("exiftool", "-q", "-overwrite_original", "-Make=Canon", "-Artist=Ana",
        "-Software=Editor", "-DateTimeOriginal=2024:05:01 10:20:30", "-XMP:Description=Hola",
        "-GPSLatitude=40.7", "-GPSLatitudeRef=N", "-GPSLongitude=74", "-GPSLongitudeRef=W",
        str(path))


def make_video(path):
    codec = "libvpx" if path.suffix == ".webm" else "mpeg4"
    run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=5", "-t", "1",
        "-c:v", codec, "-metadata", "title=Viaje", "-metadata", "artist=Ana",
        "-metadata", "comment=privado", "-metadata", "location=+40.7000-074.0000/",
        "-metadata", "creation_time=2024-05-01T10:20:30Z", str(path))


FILES = ["photo.jpg", "photo.png", "clip.mp4", "clip.mov", "clip.mkv", "clip.webm"]


@pytest.fixture(scope="module", autouse=True)
def tools():
    # Fail rather than skip: a skipped parity check would look like a passing one.
    assert shutil.which("node") and all(check_tools().values())


@pytest.mark.parametrize("name", FILES)
def test_same_reading_and_cleaning(tmp_path, name):
    source = tmp_path / name
    (make_image if source.suffix in IMAGE_EXTS else make_video)(source)
    category = category_for_suffix(source.suffix)

    original = read_metadata(source, category)
    fields, result = node_read(source)
    assert fields == comparable(original)
    location = extract_gps_location(original)
    if location:
        location.pop("maps_link")
    assert result["location"] == location

    for index, remove in enumerate(SELECTIONS):
        python_copy = tmp_path / f"python-{index}{source.suffix}"
        clean_asset(source, python_copy, category, remove=remove)

        folder = tmp_path / f"node-{index}"
        flags = ["--remove", ",".join(remove)] if remove else []
        node_copy = ghostfile("clean", str(source), "-o", str(folder), *flags)["output"]

        expected = comparable(read_metadata(python_copy, category))
        assert comparable(read_metadata(node_copy, category)) == expected, remove


def test_the_web_offers_every_supported_format_and_category():
    app = (ROOT / "apps/web/src/App.tsx").read_text()
    accept = re.search(r'FALLBACK_ACCEPT =\s*"([^"]+)"', app).group(1)
    assert set(accept.split(",")) == IMAGE_EXTS | VIDEO_EXTS

    for source in ("lib/api.ts", "lib/presets.ts", "components/MetadataReport.tsx"):
        text = (ROOT / "apps/web/src" / source).read_text()
        missing = [name for name in CATEGORIES if not re.search(rf"\b{name}\b", text)]
        assert not missing, f"{source} does not know about {missing}"


def test_the_rules_are_the_published_ones():
    """`make sync-rules` copies them from the package."""
    ours = ROOT / "packages/core/src/metadata_remover/rules.json"
    theirs = PACKAGE / "src/rules.json"
    assert json.loads(ours.read_text()) == json.loads(theirs.read_text())
