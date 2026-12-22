"""End-to-end tests against real exiftool/ffmpeg binaries.

These are skipped automatically when the system tools are not installed.
"""

import subprocess
from argparse import Namespace

import pytest

from metadata_remover.cleaner import clean_image, clean_video
from metadata_remover.cli import main_clean, verify_clean
from metadata_remover.metadata import read_metadata
from metadata_remover.utils import category_for_suffix, check_tools

pytestmark = pytest.mark.skipif(
    not all(check_tools().values()),
    reason="exiftool, ffmpeg and ffprobe are required",
)


def make_photo(path):
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-f", "lavfi",
            "-i", "testsrc=size=64x64:rate=1", "-frames:v", "1",
            str(path),
        ],
        check=True,
    )
    subprocess.run(
        [
            "exiftool", "-q", "-overwrite_original",
            "-Make=Canon", "-Model=Canon EOS 5D Mark IV",
            "-Artist=Joiseph",
            "-GPSLatitude=40.7128", "-GPSLatitudeRef=N",
            "-GPSLongitude=-74.0060", "-GPSLongitudeRef=W",
            str(path),
        ],
        check=True,
    )


def make_video(path):
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-f", "lavfi",
            "-i", "testsrc=size=64x64:rate=5", "-t", "1",
            "-c:v", "mpeg4", "-q:v", "5",
            "-metadata", "title=Secreto",
            "-metadata", "comment=private note",
            str(path),
        ],
        check=True,
    )


def clean_args(src, dst, verify=True):
    return Namespace(
        input=str(src),
        output=str(dst),
        dry_run=False,
        verbose=False,
        verify=verify,
        report=False,
    )


def test_clean_image_removes_metadata_and_verifies_clean(tmp_path, capsys):
    src = tmp_path / "photo.jpg"
    make_photo(src)
    original = src.read_bytes()
    output = tmp_path / "clean"

    code = main_clean(clean_args(src, output))

    captured = capsys.readouterr()
    dst = output / "photo.jpg"
    assert code == 0
    assert dst.exists()
    assert read_metadata(dst, "image") == {}
    assert verify_clean(dst, "image", check_tools()) == []
    assert "VERIFY WARNING" not in captured.out
    assert "VERIFY OK" not in captured.out
    assert src.read_bytes() == original


def test_clean_video_removes_metadata_and_verifies_clean(tmp_path, capsys):
    src = tmp_path / "clip.mp4"
    make_video(src)
    original = src.read_bytes()
    output = tmp_path / "clean"

    code = main_clean(clean_args(src, output))

    capsys.readouterr()
    dst = output / "clip.mp4"
    assert code == 0
    assert dst.exists()
    assert read_metadata(dst, "video") == {}
    assert verify_clean(dst, "video", check_tools()) == []
    assert src.read_bytes() == original


def test_clean_image_keeps_orientation(tmp_path):
    src = tmp_path / "rotated.jpg"
    make_photo(src)
    subprocess.run(
        ["exiftool", "-q", "-overwrite_original", "-n", "-Orientation=6", str(src)],
        check=True,
    )
    dst = tmp_path / "clean.jpg"

    clean_image(src, dst)

    orientation = subprocess.run(
        ["exiftool", "-s3", "-n", "-Orientation", str(dst)],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    assert orientation == "6"
    assert read_metadata(dst, "image") == {}


def test_clean_video_keeps_all_audio_tracks(tmp_path):
    src = tmp_path / "two-audio.mkv"
    subprocess.run(
        [
            "ffmpeg", "-v", "error",
            "-f", "lavfi", "-i", "testsrc=size=64x64:rate=5:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=880:duration=1",
            "-map", "0", "-map", "1", "-map", "2", "-c:v", "mpeg4",
            str(src),
        ],
        check=True,
    )
    dst = tmp_path / "clean.mkv"

    clean_video(src, dst)

    streams = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
            "-of", "csv=p=0", str(dst),
        ],
        check=True, capture_output=True, text=True,
    ).stdout.split()
    assert streams == ["video", "audio", "audio"]


def test_bmp_is_not_advertised_as_supported():
    assert category_for_suffix(".bmp") == "unsupported"


CONTAINERS = [
    ("mp4", "mpeg4", "64x64"), ("mov", "mpeg4", "64x64"), ("m4v", "mpeg4", "64x64"),
    ("3gp", "h263", "176x144"), ("mkv", "mpeg4", "64x64"), ("webm", "libvpx", "64x64"),
    ("avi", "mpeg4", "64x64"), ("wmv", "wmv2", "64x64"), ("flv", "flv", "64x64"),
]


@pytest.mark.parametrize(("ext", "codec", "size"), CONTAINERS)
def test_every_supported_container_still_reads_and_cleans(tmp_path, ext, codec, size):
    src = tmp_path / f"clip.{ext}"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=5",
         "-t", "1", "-c:v", codec, "-metadata", "title=Secret", str(src)],
        check=True,
    )
    dst = tmp_path / f"clean.{ext}"

    clean_video(src, dst)

    assert dst.stat().st_size > 0
    assert read_metadata(dst, "video") == {}


def test_cleaned_wmv_does_not_report_the_epoch_placeholder(tmp_path):
    # The ASF muxer always writes a creation_time. Whether ffprobe exposes it
    # depends on the ffmpeg version, so only the cleaned result is asserted here;
    # the filter itself is covered in test_metadata_reading.
    src = tmp_path / "dated.wmv"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=5", "-t", "1",
         "-c:v", "wmv2", "-metadata", "creation_time=2024-05-01T10:20:30Z", str(src)],
        check=True,
    )
    dst = tmp_path / "clean.wmv"

    clean_video(src, dst)
    assert read_metadata(dst, "video") == {}


def test_ffmpeg_refuses_containers_outside_the_whitelist(tmp_path):
    sneaky = tmp_path / "sneaky.mkv"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=5",
         "-t", "1", "-c:v", "mpeg2video", "-f", "mpegts", str(sneaky)],
        check=True,
    )

    with pytest.raises(RuntimeError):
        read_metadata(sneaky, "video")
    with pytest.raises(RuntimeError):
        clean_video(sneaky, tmp_path / "out.mkv")


def test_ffmpeg_does_not_follow_playlists_to_the_network(tmp_path):
    import http.server
    import threading

    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(404)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/probe"
    playlist = tmp_path / "evil.mp4"
    playlist.write_text(f"#EXTM3U\n#EXT-X-VERSION:3\n#EXTINF:1,\n{url}\n#EXT-X-ENDLIST\n")
    try:
        for call in (lambda: read_metadata(playlist, "video"), lambda: clean_video(playlist, tmp_path / "o.mp4")):
            with pytest.raises(RuntimeError):
                call()
    finally:
        server.shutdown()

    assert hits == []
