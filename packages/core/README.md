# metadata-remover-core

Python library that reads and removes metadata from images and videos. It powers
the Ghostfile API. For a command line tool, use the `ghostfile` npm package
(https://github.com/synapsync/ghostfile).

```python
from metadata_remover.cleaner import clean_asset
from metadata_remover.metadata import read_metadata

read_metadata("photo.jpg", "image")
clean_asset("photo.jpg", "photo-clean.jpg", "image")
```

Requires `exiftool` (images) and `ffmpeg`/`ffprobe` (videos) on the system.

See the repository README for the API and web app.
