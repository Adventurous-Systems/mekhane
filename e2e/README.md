# End-to-end smoke test

`smoke.mjs` drives the editor in a headless Chromium: it opens the logo example from the Examples
menu, presses Step three times, and checks that pool `p` reads 56 and that the chart has four points
(the browser check of `docs/BUILD_PLAN.md` section 2, item 5). It is a plain Node script, not a
Playwright Test suite.

## What it needs

- Node 22.
- The Playwright library and its Chromium, already installed on the machine. The script installs
  nothing. It first tries `import('playwright')`; because Node's ES module loader ignores `NODE_PATH`
  and the global folder, it then falls back to `require`, which honours `NODE_PATH`, and finally to
  the folder `npm root -g` names.
- The service and the editor, both running.

## Running it

From the repository root, start the service:

```sh
uv run mekhane-service
```

Start the editor in a second terminal, either the development server or the built bundle:

```sh
cd web && npm ci && npm run dev
# or: cd web && npm ci && npm run build && npm run preview
```

Then, in a third terminal:

```sh
node e2e/smoke.mjs
```

It prints each step and ends with `PASS`, exiting 0. On failure it prints `FAIL` with the reason,
saves a full-page screenshot in the system's temporary folder and prints its path, and exits 1.

## Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `MEKHANE_WEB_URL` | `http://localhost:5173` | Where the editor is served. Use `http://localhost:8000` to test the bundle that the service serves from `web/dist`. |
| `MEKHANE_SMOKE_TIMEOUT` | `15000` | How long each wait may take, in milliseconds. |

The script finds elements by their `data-testid` attributes (`examples`, `example-logo`, `step`,
`run-status`, `node-p-amount`, `chart`), so the editor's layout can change without breaking it.
