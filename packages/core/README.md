# metadata-remover-core

Core library and CLI for reading and removing metadata from images and videos.

This package is used by the monorepo's API and can also be installed on its own.

```bash
pip install metadata-remover-core
assets-metadata-remover read ./photos
assets-metadata-remover clean ./photos --report --verify
```

Requires `exiftool` (images) and `ffmpeg`/`ffprobe` (videos) on the system.

See the repository README for the full documentation, API and web app.
