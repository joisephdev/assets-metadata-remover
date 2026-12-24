# Ghostfile web

The same product has two implementations. They must behave the same:

- `packages/core` (Python): used by `apps/api` and the web. This repo.
- The `ghostfile` npm CLI (Node), in https://github.com/synapsync/ghostfile.

## Changing behaviour

- Change `ghostfile` first. It owns `rules.json` (formats, categories, ignored
  fields, ffmpeg guards). Once it is published, run `make sync-rules` here and
  never edit `packages/core/src/metadata_remover/rules.json` by hand.
- A change to reading or cleaning logic (`media.js` there) needs the same change
  in `cleaner.py`/`metadata.py`, and a case in `tests/parity/test_parity.py`.
- Run `make test lint` before committing.

## Releases

The web is deployed by a Dokploy webhook on every push to `main`, without
waiting for CI. CI also runs weekly to catch drift from the published CLI.
