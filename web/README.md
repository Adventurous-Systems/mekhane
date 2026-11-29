# mekhane editor

A browser editor for mekhane diagrams: draw a diagram, step or run it through the mekhane service,
and watch pools and registers change; record a run, share it by link, replay it without the service,
export it as video, sweep its parameters and compare two runs. The editing core is phase 3a of
`docs/BUILD_PLAN.md` (section 4 H); recording, sharing, replay, video, sweeps, comparison, the live
stream, the session log and the local library are phase 3 (section 9, work item P3-C).

Stack: React 18, Vite 6, `@xyflow/react` 12, zustand 5, recharts 3 and html-to-image 1.11, in plain
JSX.

## Running it

The editor needs the service for examples, checking, runs and recording. Replay does not. Start the
service, which is its own package in `service/`:

```sh
cd service
uv sync
uv run mekhane-service          # http://localhost:8000
```

Then start the editor in another terminal:

```sh
cd web
npm ci                          # or npm install
npm run dev                     # http://localhost:5173
```

The development server proxies `/api` to `http://localhost:8000`, WebSocket included (`ws: true`, for
the live stream at `/api/live`), so the browser talks to one origin.

To build the static bundle:

```sh
npm run build                   # writes web/dist
npm run preview                 # serves web/dist on port 5173, with the same /api proxy
```

When `web/dist` exists, `mekhane-service` also serves the built editor itself at
`http://localhost:8000`, so one process can host both.

If the service is not running, the editor says so in a banner and checks again every ten seconds.
Editing, import, export, the library and replay still work; examples, checking, runs and recording
wait for the service.

## Using it

### Editing

- **Palette** (left): click a node kind to add it in the middle of the view, or drag it onto the
  canvas. New nodes have valid defaults; a new source and a new drain are automatic.
- **Connections**: choose resource, trigger or activator in the bar at the top of the canvas, then
  drag from a node's right-hand handle to another node. A new connection out of a delay gets rate
  `all`. Select a node or connection and press Delete or Backspace to remove it.
- **Inspector** (right): edits every field of the selected node or connection, and only the fields
  that kind accepts. Ids are checked as you commit them (Enter or leaving the box). Renaming a node
  updates connection endpoints and trader legs; expressions that name it are left alone, and the
  service's check reports them. With nothing selected, the inspector shows the diagram's id,
  resolution and parameters.
- **Files** (top): New, Import, Export, Examples (from `/api/examples`) and Library. Import takes a
  project file, a bare diagram or a recording; a recording opens replay mode.

### Running

- **Run bar** (below the canvas): seed, Reset, Step, Play and Pause with a speed, and Run N steps
  with a number of runs. Any edit to the diagram resets the run. While a run is live, click an
  interactive node to queue a click for the next step, and type in an interactive register's box to
  queue a `set`; queued inputs show in the run bar.
- **Live stream**: Step and Play open the WebSocket at `/api/live` (`ws:` or `wss:` to match the page)
  when a run starts. The socket holds the compiled diagram and the state, so nothing is resent per
  step. Step sends the queued inputs with a `step` message; Play sends `play` with the speed as
  `interval_ms`, and the service streams the steps. The service takes no inputs for played steps, so
  inputs queued during a play wait for the next Step. If the socket cannot be opened, the run uses
  the stateless endpoints instead (`/api/init`, then one `/api/step` per step, as before); if it
  closes mid-run, the run carries on over HTTP from the state the browser holds. The run bar says
  which is in use.
- **Run N** posts to `/api/run` from the initial state and loads every step for the scrubber. With
  more than one run it posts to `/api/sweep` with an empty grid: the runs use seeds seed, seed + 1,
  and so on, and the results panel overlays them.
- **Results** (bottom): a chart (or table) of every pool and register over the steps, a scrubber that
  moves the canvas through the run, the events of the step on show, every violation of the run, and
  the errors. The diagram is checked with `/api/validate` after each edit; errors are listed with
  their location, and the node or connection they name is drawn in red.

### Sweeps

In the parameter panel (the inspector with nothing selected), tick Sweep beside a parameter and type
its values: whole numbers separated by commas or spaces, or a range such as `1..5`. Run sweep posts
the grid to `/api/sweep`, with the steps, seed and number of runs from the run bar; with several
parameters swept, every combination runs. The editor checks the service's limits first (500 runs and
200,000 steps in all). The results panel switches to the sweep: one line per run for the pool or
register chosen in Plot, coloured by the value of the swept parameter (a blue scale, light for low
values, dark for high; past five values the scale is continuous and the table gives each run's
value), and a table of each run's seed, parameters, steps, violations and final values. Run and Sweep
above the chart switch between the single run and the sweep. Runs that differ only by seed share one
colour.

### Recording and sharing

Save recording (run bar) is available once a live run or a Run N has taken at least one step. It
posts the project, seed, parameters, the inputs sent at each step (`{"<step>": [actions]}`, steps with
none left out) and the number of steps taken to `/api/record`, with the session log, workshop details
and consent records when there are any. The service re-runs the project and returns the recording,
so its trace and hash are exactly the engine's; the editor then checks that the recorded states match
the session it showed and warns if they do not. From the panel:

- **Download file** saves `<title>.mekhane-rec.json`, with everything in it.
- **Copy share link** puts the recording in the URL fragment: `JSON.stringify`, compressed with
  `CompressionStream('deflate-raw')`, base64url-encoded, after `#rec=` on the current origin and
  path. A fragment never reaches a server. The panel shows the link's size; above about 1.5 MB it
  says to share the file instead, because links that long break in many browsers and chat tools.
- **Open replay** shows the recording at once; **Save to library** keeps it on this device.

The link carries the session log, consent records and workshop details only if every role named in
them agreed to sharing; otherwise it carries the model run alone, ends in `&log=omitted`, and both
the panel and the replayed page say that the session log was left out. The file always keeps
everything.

### Replay mode

Opening a `#rec=` link, importing a recording, or opening one from the library enters replay mode.
The recorded project is shown read-only, with its amounts, flow highlights, chart, events and
violations for the selected step, and play, pause, step, first, last and the scrubber. A banner says
it is a replay and shows the trace hash, checked in the browser against the trace with SHA-256 (Web
Crypto, available on https and localhost).

Replay mode makes no request to `/api` at all: the fetch wrapper is locked while it is on, and a page
opened on a link does not even ask for the service's health. Only an explicit press contacts the
service: Verify (posts the recording to `/api/verify` and shows whether re-running it gives the same
trace, the first differing line if not, and the consent checks), Check the service, and MP4 or GIF
export. Verify is disabled once the service is known to be unreachable. Edit a copy leaves replay mode
with the project in the editor.

The replay panel lists the run's details, offers the file and a share link again (under the same
consent rule), shows the session's purpose and details and a consent summary per role, and has Compare: Compare
with... loads a second recording, its lines are drawn dashed over the first in the same colours, and
the panel says either "identical" or the first step whose state event differs. When the recording
carries a session log, a Session tab beside the events lists each entry (step, time, role, action) and
marks those for the step on show.

### Video

Export video in replay mode records every step as WebM in the browser: each step is put on the page,
the canvas area and the chart are rasterised with html-to-image, and a 1280 by 720 frame is drawn with
the title, a step counter and the seed and trace hash, then captured with `MediaRecorder` on
`canvas.captureStream()`. The recorder is paused while a step renders, so each step holds for the same
time whatever the machine's speed; the speed is the replay speed (2 steps per second by default). Keep
the tab in front while it records. MP4 and GIF post the WebM to `/api/convert?to=mp4|gif` and save
the reply; they are enabled only when the service reports `video_conversion` (ffmpeg installed), and
the service's own message is shown if it refuses, for example 503 without ffmpeg.

### Session log and consent

For workshops (see `docs/ethics/session-logging.md`, which sets out two tiers). Tick Log session in
the run bar: the facilitator first chooses the purpose and fills in the session details.

- **Internal session** is selected by default and is the tier in use: title, organiser and contact
  are required, and the deletion date is optional.
- **Research session** stays disabled, with the reason ("needs the ethics process; see
  docs/ethics/session-logging.md"), unless `/api/health` reports `research_mode` (the service runs
  with `MEKHANE_RESEARCH_MODE=on`). For research the approval reference is required.

The form asks only for the details the chosen wording names (its `placeholders`), so an internal
session is not asked for a withdrawal deadline or an approval reference. The purpose is kept in the
session details and sent to `/api/record` inside `workshop`. Type the role acting now, such as
"Hub A". Before anything is logged under a role, it is shown the consent wording for the session's
purpose from `/api/consent?purpose=internal|research`, word for word with the session details filled
in (a blank optional detail shows as "[not stated]"), with its statements as tick boxes, required ones
marked, and the team box. Agree is enabled once
the required statements are ticked and records a grant with the ticked statements, the team box and
the wording's fingerprint; Do not record this role records nothing and logs nothing for that role.

While logging is on, and only while the role's latest consent event is a grant, each human action is
logged as `{at, role, step, action, ...}`: a queued click (`click`, `node`), a register value set
(`set`, `register`, `value`), a parameter changed (`param`, `param`, `value`), and Step, Play, Pause
and Reset. `step` is the step the action applies to, the next step to be run. Changes to the same
register or parameter for the same step within a few seconds are logged once, with the last value, so
typing a number does not log every keystroke. A badge in the run bar always says what is happening:
"Logging actions as Hub A" in red, "Not logging Hub A", or a prompt for a role. Withdraw removes
every entry logged under the role at once and records the withdrawal. The Session log menu lists the
workshop details, each role's consent and its entry count, and can clear the session.

### Library

Library (top) keeps projects and recordings in this browser's IndexedDB, on this device only; nothing
goes to the server. Save the current project or the last recording with a title; each item is listed
with its type, title, date and size, and can be opened, renamed or deleted. Opening a recording enters
replay mode. If the browser offers no usable storage (some private windows), the panel says so and
everything else carries on.

## Project and recording files

Import and export use the project format:

```json
{"format": "mekhane-project", "version": 1, "diagram": {...}, "layout": {"<node id>": {"x": 0, "y": 0}}}
```

The diagram is written exactly as the schema defines it, leaving out optional fields at their
default. Node positions live only in `layout`, so they never change the diagram hash. Any other
top-level keys of an imported project, such as `title` and `description`, are kept on export. A bare
diagram can be imported too; it is laid out in layers along its resource connections.

Recordings use the format in `docs/BUILD_PLAN.md` section 9 (`"format": "mekhane-recording"`); the
service makes them, and the editor never adds fields of its own.

## Source layout

| Path | What it holds |
| --- | --- |
| `src/lib/model.js` | Node kinds, defaults, id rules, the serialiser, import and the automatic layout |
| `src/lib/api.js` | The fetch wrapper, error normalisation, and the lock replay mode puts on it |
| `src/lib/live.js` | Opening the WebSocket at `/api/live` |
| `src/lib/recording.js` | Reading a recording and its trace, comparing two runs, the local hash check, file names |
| `src/lib/share.js` | The `#rec=` link: compression, base64url, the left-out flag |
| `src/lib/video.js` | Rasterising steps and recording WebM |
| `src/lib/sweep.js` | Sweep value lists, the service's limits, and the sweep colour scale |
| `src/lib/library.js` | The IndexedDB wrapper for the local library |
| `src/lib/errors.js` | Maps an error location such as `nodes[2].rate` to a node or connection |
| `src/lib/activity.js` | Which connections moved and which nodes fired in a step |
| `src/stores/` | zustand stores: the diagram, the run (live stream or HTTP), sweeps, recording, replay, the session log and consent, the library, and the service status |
| `src/components/canvas/` | The canvas, one custom node per kind, and the edges |
| `src/components/replay/` | The replay banner, bar and panel |
| `src/components/session/` | The session controls, workshop dialog and consent dialog |
| `src/components/` | Palette, inspector, run bar, record panel, results, sweep view, library, top bar, shapes and form fields |

## Versions

The dependency ranges are the ones SpaceTope's frontend uses, and the lock file resolves React,
`@xyflow/react` and zustand to the same versions as SpaceTope's lock. Vite is locked at 6.4.6 rather
than SpaceTope's 6.4.3, inside the same `^6.0.7` range, because 6.4.3 has published advisories
against its development server. html-to-image (1.11.13) is the only runtime dependency phase 3 adds.

## Not in this slice

Undo and redo, copy and paste, and keyboard shortcuts beyond deletion are listed for later in section
6 of `docs/BUILD_PLAN.md`. Server-side storage, accounts and sign-in, and components, are out of scope
for phase 3 (section 9).
