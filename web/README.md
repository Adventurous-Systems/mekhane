# mekhane editor

A browser editor for mekhane diagrams: draw a diagram, step or run it through the mekhane service,
and watch pools and registers change. This is phase 3a of `docs/BUILD_PLAN.md`; its scope is the list
in section 4 H of that document.

Stack: React 18, Vite 6, `@xyflow/react` 12, zustand 5 and recharts 3, in plain JSX.

## Running it

The editor needs the service for examples, checking and runs. Start the service from the repository
root:

```sh
uv sync --all-extras
uv run mekhane-service          # http://localhost:8000
```

Then start the editor in another terminal:

```sh
cd web
npm ci                          # or npm install
npm run dev                     # http://localhost:5173
```

The development server proxies `/api` to `http://localhost:8000`, so the browser talks to one origin.

To build the static bundle:

```sh
npm run build                   # writes web/dist
npm run preview                 # serves web/dist on port 5173, with the same /api proxy
```

When `web/dist` exists, `mekhane-service` also serves the built editor itself at
`http://localhost:8000`, so one process can host both.

If the service is not running, the editor says so in a banner and checks again every ten seconds.
Editing, import and export still work; examples, checking and runs wait for the service.

## Using it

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
- **Run bar** (below the canvas): seed, Reset, Step, Play and Pause with a speed, and Run N steps.
  Step and Play post one step at a time to `/api/step`; the browser keeps the state and the history.
  Run N posts to `/api/run` from the initial state and loads every step for the scrubber. Any edit to
  the diagram resets the run. While a run is live, click an interactive node to queue a click for the
  next step, and type in an interactive register's box to queue a `set`; queued inputs show in the
  run bar.
- **Results** (bottom): a chart (or table) of every pool and register over the steps, a scrubber that
  moves the canvas through the run, the events of the step on show, every violation of the run, and
  the errors. The diagram is checked with `/api/validate` after each edit; errors from the check or
  from a rejected step are listed with their location, and the node or connection they name is drawn
  in red. Click an error to select what it names.
- **Files** (top): New, Examples (from `/api/examples`), Import and Export.

## Project files

Import and export use the project format:

```json
{"format": "mekhane-project", "version": 1, "diagram": {...}, "layout": {"<node id>": {"x": 0, "y": 0}}}
```

The diagram is written exactly as the schema defines it, leaving out optional fields at their
default. Node positions live only in `layout`, so they never change the diagram hash. Any other
top-level keys of an imported project, such as `title` and `description`, are kept on export. A bare
diagram can be imported too; it is laid out in layers along its resource connections.

## Source layout

| Path | What it holds |
| --- | --- |
| `src/lib/model.js` | Node kinds, defaults, id rules, the serialiser, import and the automatic layout |
| `src/lib/api.js` | The fetch wrapper and error normalisation for the service |
| `src/lib/errors.js` | Maps an error location such as `nodes[2].rate` to a node or connection |
| `src/lib/activity.js` | Which connections moved and which nodes fired in a step |
| `src/stores/` | zustand stores: the diagram, the live run, and the service status |
| `src/components/canvas/` | The canvas, one custom node per kind, and the edges |
| `src/components/` | Palette, inspector, run bar, results, top bar, shapes and form fields |

## Versions

The dependency ranges are the ones SpaceTope's frontend uses, and the lock file resolves React,
`@xyflow/react` and zustand to the same versions as SpaceTope's lock. Vite is locked at 6.4.6 rather
than SpaceTope's 6.4.3, inside the same `^6.0.7` range, because 6.4.3 has published advisories
against its development server.

## Not in this slice

Undo and redo, copy and paste, keyboard shortcuts beyond deletion, run comparison and parameter
sweeps are listed for later in section 6 of `docs/BUILD_PLAN.md`.
