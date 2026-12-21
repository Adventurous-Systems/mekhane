# End-to-end tests

Three plain Node scripts, not Playwright Test suites, that drive the editor in a headless Chromium:

- `smoke.mjs` opens the logo example from the Examples menu, presses Step three times, and checks
  that pool `p` reads 56 and that the chart has four points (the browser check of
  `docs/BUILD_PLAN.md` section 2, item 5).
- `phase3.mjs` is the phase 3 acceptance test (`docs/BUILD_PLAN.md` section 9, work item P3-E),
  described below.
- `items.mjs` checks items in the editor (`docs/BUILD_PLAN.md` section 10, iteration 4.1). It opens
  the two worked examples of `docs/semantics.md` section 16.15 and checks, step by step, which beams
  each pool holds and what a beam becomes as a token, as the text derives by hand. It then widens a
  filter, checks that a filter misusing text is reported, adds an item to a pool, imports a trader
  whose leg picks items, and checks that saved projects keep their diagram hash, with a diagram without items still saved as schema 0.1. Last, it records 450 beams through the service, checks the recording is version 2 with its trace in compact form, opens it from a share link with every `/api` request blocked and checks that the rebuilt trace matches the recorded hash, then loads the same model in the editor and checks the paging and search of a pool's items. It
  asks the service for the hashes, at `MEKHANE_API_URL` (default `http://localhost:8000`).

## What they need

- Node 22.
- The Playwright library and its Chromium, already installed on the machine. The scripts install
  nothing. They first try `import('playwright')`; because Node's ES module loader ignores `NODE_PATH`
  and the global folder, they then fall back to `require`, which honours `NODE_PATH`, and finally to
  the folder `npm root -g` names.
- The service and the editor, both running. `phase3.mjs` needs the service's phase 3 endpoints,
  including the WebSocket at `/api/live`; it does not need ffmpeg, because it exports WebM only.

## Running them

Start the service:

```sh
cd service && uv sync && uv run mekhane-service
```

Start the editor in a second terminal, either the development server or the built bundle:

```sh
cd web && npm ci && npm run dev
# or: cd web && npm ci && npm run build && npm run preview
```

Then, in a third terminal:

```sh
node e2e/smoke.mjs
node e2e/phase3.mjs
node e2e/items.mjs
```

Each prints its steps and ends with `PASS`, exiting 0. On failure it prints `FAIL` with the reason,
saves a full-page screenshot in the system's temporary folder and prints its path, and exits 1.

## What `phase3.mjs` checks

It runs twice, then checks the library:

1. Builds the commons model. In the first run it builds it in the browser, as `docs/PLAN.md` asks:
   from the palette, a source `regrowth` (automatic), a pool `fish` (initial 20, max 40), two
   automatic pools `boat_a` and `boat_b`, and an end condition `collapse` (`fish == 0`), each id and
   value set in the inspector; the diagram id `commons` and a parameter `catch` = 3; and three
   resource connections drawn by dragging from one node's handle to another's, `regrowth` to `fish` at
   `fish / 5` and `fish` to each boat at `$catch`. It waits until the service finds the diagram valid.
   In the second run it loads the commons example and sets `catch` to 3.
2. Switches on Log session and checks the session purpose defaults to internal, and that an internal
   session asks for no approval reference or withdrawal deadline. It fills in the session details,
   types the role `Hub A`, and agrees to the consent wording: to logging and replay only in the first
   run, and to sharing as well in the second. It checks that Agree stays disabled until the required
   statements are ticked.
3. Runs the live session for up to 8 steps: one Step, then Play at 10 steps per second until 8 steps
   have run or the run ends. With catch 3 the fish stock collapses and the end condition stops the run
   after 6 steps. It checks the run used the WebSocket at `/api/live`, not the HTTP fallback.
4. Saves a recording, checks the file downloads as `<title>.mekhane-rec.json`, copies the share link,
   and checks the panel says the session log was left out of the link in the first run and not in the
   second.
5. Opens the share link in a new page in which every request to `/api` is blocked
   (`page.route('**/api/**', r => r.abort())`), and counts every attempt to reach `/api`, aborted or
   not, including WebSockets.
6. Plays the replay to the last step, and checks that pool `fish` shows 0 and that an `end` event is
   listed. In the first run it checks there are no session entries and that the replay says the log
   was left out; in the second, that the Session tab lists at least one entry for `Hub A` and that the
   consent summary gives the purpose as internal.
7. Exports a WebM and checks the downloaded file is larger than 1 KB, then checks that the replay made
   no attempt to reach `/api`.
8. Library: saves the project to the local library, reloads the page, reopens it from the library and
   checks fish reads 20 and catch is 3, then deletes it again.

## Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `MEKHANE_WEB_URL` | `http://localhost:5173` | Where the editor is served. Use `http://localhost:8000` to test the bundle that the service serves from `web/dist`. |
| `MEKHANE_SMOKE_TIMEOUT` | `15000` | How long each wait may take, in milliseconds. |
| `MEKHANE_VIDEO_TIMEOUT` | `90000` | `phase3.mjs` only: how long the video export may take, in milliseconds. |
| `MEKHANE_ALLOW_REST` | unset | `phase3.mjs` only: set to `1` to accept a live session that fell back to HTTP because the WebSocket could not be opened. |

## Test ids

The scripts find elements by their `data-testid` attributes, so the editor's layout can change
without breaking them.

- `smoke.mjs`: `examples`, `example-logo`, `step`, `run-status` (with `data-step`), `node-p-amount`,
  `chart` (with `data-points`), `service-status`.
- `items.mjs`: `examples`, `example-grading`, `example-tokenise`, `example-logo`, `export`, `step`,
  `run-status`, `scrubber`, `node-<id>`, `node-<id>-amount`, `edge-sell-label`, `type-beam`,
  `type-0-attr-0-name`, `type-0-attr-0-values`, `held-<id>` (with `data-count`) and its `held-item`
  rows, `tab-events`, `events`, `event`, `tab-errors`, `errors`, `validation`, `selection-filter`,
  `add-item-beam`, `initial-item-<n>-id`, `initial-item-<n>-<attribute>`, `import-file`,
  `leg-<n>-selection-filter`, `leg-<n>-selection-order-<k>-dir`, `leg-<n>-selection-set-<k>-value`.
- `phase3.mjs`: `service-status`, `palette-source`, `palette-pool`, `palette-end`, `inspector-id`,
  `inspector-activation`, `pool-initial-0-amount`, `inspector-max`, `inspector-condition`,
  `inspector-rate`, `node-<id>` (and its handles), `edge-<id>-label`, `canvas`, `diagram-id`,
  `add-param`, `param-param_1-name`, `validation`; `examples`, `example-commons`, `node-fish-amount`,
  `param-catch-value`; `session-toggle`, `workshop-dialog`, `workshop-purpose-internal`,
  `workshop-purpose-research`, `workshop-approval`, `workshop-withdrawal_deadline`, `workshop-title`,
  `workshop-organiser`, `workshop-contact`, `workshop-save`, `session-role`, `consent-dialog`, `consent-item-log`, `consent-item-replay`,
  `consent-item-share`, `consent-agree`, `logging-badge` (with `data-state`); `speed`, `step`, `play`,
  `pause`, `run-status` (with `data-step`, `data-ended` and `data-transport`); `save-recording`,
  `record-save`, `record-result`, `record-mismatch`, `download-recording`, `share-link`,
  `copy-share-link`, `copy-status`, `share-log-omitted`, `record-close`; `replay-banner`,
  `replay-title`, `canvas` (with `data-readonly`), `replay-play`, `replay-step` (with `data-index` and
  `data-last`), `tab-events`, `events`, `event` (with `data-kind`), `tab-session`, `session-entry`
  (with `data-role`), `replay-log-omitted`, `replay-purpose`, `export-video`; `library`, `library-kind-project`,
  `library-title`, `library-save`, `library-item` (with `data-title`), `library-open`,
  `library-delete`.
