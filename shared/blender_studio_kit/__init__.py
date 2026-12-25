"""Shared, dependency-light Blender studio utilities.

The package deliberately imports ``bpy`` only inside functions so that the
modules can be syntax-checked and inspected on machines without Blender.
"""

from .cinema_fx import (
    apply_damped_impact_shake,
    apply_handheld_breathing,
    setup_pixar_compositor,
)
from .contact_kit import (
    bvh_overlap_count,
    enable_average_inherit_scale,
    evaluated_world_bvh,
    surface_clearance_shift,
    verify_decal_outside_surface,
)
from .render_runner import main as render_main
from .render_runner import render_frames

__all__ = [
    "apply_damped_impact_shake",
    "apply_handheld_breathing",
    "bvh_overlap_count",
    "enable_average_inherit_scale",
    "evaluated_world_bvh",
    "render_frames",
    "render_main",
    "setup_pixar_compositor",
    "surface_clearance_shift",
    "verify_decal_outside_surface",
]

__version__ = "2.0.0"
