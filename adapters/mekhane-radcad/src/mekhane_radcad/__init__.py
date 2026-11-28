"""Run mekhane diagrams on radCAD (docs/PLAN.md, phase 2).

radCAD is GPL-3.0, which is why this adapter is a separate package and the core never imports it.
"""

from mekhane_radcad.runner import RadcadRunner

__all__ = ["RadcadRunner"]
