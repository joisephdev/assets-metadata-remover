# Ghostfile

The same product has two implementations. They must behave the same:

- `packages/core` (Python): used by `apps/api` and the web.
- `packages/cli` (Node): the `ghostfile` npm package, for people and agents.

## Changing behaviour

- Formats, categories, ignored fields and ffmpeg guards live in
  `packages/core/src/metadata_remover/rules.json`. Edit that one, then run
  `npm run sync-rules` in `packages/cli`. Never edit the copy by hand.
- Cleaning or reading logic (`cleaner.py`/`metadata.py` and `media.js`) has to
  change on both sides in the same commit.
- A new behaviour needs a case in `tests/parity/test_parity.py`.
- Run `make test lint` before committing.

## Releases

Pushing to `main` does everything after CI: it publishes `ghostfile` to npm when
the package changed (next patch version; raise `version` in
`packages/cli/package.json` only for a minor or major), so do not run
`npm publish` by hand. The web is deployed by a Dokploy webhook on the same push,
without waiting for CI.
