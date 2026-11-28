# mekhane-cadcad

Runs mekhane diagrams on [cadCAD](https://github.com/cadCAD-org/cadCAD) 0.5.3, for teams with existing
cadCAD models and tooling, with results identical to the native runner. cadCAD is MIT-licensed. This
package has its own environment and lock, because cadCAD and radCAD resolve different numpy versions.

```sh
cd adapters/mekhane-cadcad
uv sync
uv run pytest -q
uv run mekhane run ../../examples/commons.json --steps 20 --backend cadcad
```

```python
from mekhane_cadcad import CadcadRunner

result = CadcadRunner().sweep(diagram, steps=20, grid={"catch": [1, 2, 3]}, runs=10)
```

`mode="single"` (the default) runs every simulation in one process. cadCAD's `multi` mode starts one
process per run, so it suits small sweeps only. cadCAD has no step-at-a-time interface, so `stepper()`
uses the native loop, which the tests hold to the same results.

Two cadCAD details the shared compiler (`src/mekhane/runners/blocks.py`) allows for: state updates are
plain functions with exactly five positional parameters, because cadCAD counts them through
`__code__.co_argcount`, and the policy accepts cadCAD's optional fifth argument.
