# mekhane-radcad

Runs mekhane diagrams on [radCAD](https://github.com/CADLabs/radCAD) 0.14.0: parameter sweeps, Monte
Carlo runs and parallel execution, with results identical to the native runner.

radCAD is GPL-3.0. This adapter is a separate package so that the core never depends on it
(`docs/PLAN.md`); the licence of this package follows from that and is not decided [CONFIRM]. radCAD
pins numpy 1.26.3 and Python below 3.13, so this package has its own environment and lock.

```sh
cd adapters/mekhane-radcad
uv sync
uv run pytest -q
uv run mekhane run ../../examples/commons.json --steps 20 --backend radcad
```

```python
from mekhane_radcad import RadcadRunner
from mekhane.frames import to_cadcad_frame

runner = RadcadRunner(backend="PATHOS")
result = runner.sweep(diagram, steps=20, grid={"catch": [1, 2, 3]}, runs=100)

# simulation, subset, run, substep, timestep, then pools and registers
frame = to_cadcad_frame(result)
```

How a diagram becomes a radCAD model is described in `src/mekhane/runners/blocks.py` of the core: one
state-update block whose policy calls `step()` once per timestep, one radCAD simulation per run. Run `i`
of each parameter combination uses seed `seed + i`.

Acceptance (phase 2): `tests/test_radcad.py` checks every example and every runnable conformance
diagram against the native runner, event for event, and runs a 1,000-run sweep (about 9 s on 4 cores).
