# mekhane-service

The thin stateless service of mekhane: an HTTP API and a WebSocket live stream over the engine, which
also serves the built editor. Its API contract is in `docs/BUILD_PLAN.md` sections 5 and 9.

It is its own package, with its own environment, as the backend adapters are. The engine (`mekhane`,
in the repository root) never imports it.

```sh
cd service
uv sync
uv run mekhane-service           # http://127.0.0.1:8000; serves ../web/dist when it is built
uv run pytest -q
uv run mypy --strict
```

Settings, all optional: `MEKHANE_HOST`, `MEKHANE_PORT`, `MEKHANE_EXAMPLES` (the example projects, by
default `../examples`), `MEKHANE_WEB_DIST` (the built editor, by default `../web/dist`) and
`MEKHANE_RESEARCH_MODE` (`docs/ethics/session-logging.md`) and `MEKHANE_SOURCE_URL` (below).

## Licence

AGPL-3.0-or-later (`LICENSE`), or a commercial licence from Adventurous Systems Ltd
(`COMMERCIAL.md` in the repository root). The engine it depends on is Apache-2.0.

If you run a modified copy of the service, or of the editor it serves, for users over a network, the
AGPL asks you to offer those users your modified source. `/api/health` reports where the source is:
set `MEKHANE_SOURCE_URL` to your copy, and change `SOURCE_URL` in `web/src/lib/about.js` for the
editor's link.
