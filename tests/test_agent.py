# tests/test_agent.py
import math
import json
import pytest
from solver.agent import (
    parse_solver_steps,
    _extract_coords,
    _compute_layout,
    _math_to_svg,
    _convert_instructions_to_svg,
    _resolve_arc_angles,
)


# Sample solver output uses MATH coordinates (not SVG)
SAMPLE_SOLVER_OUTPUT = '''Let me analyze this problem.

```json
{
  "step_number": 1,
  "title": "Place triangle ABC",
  "explanation": "We place triangle ABC in a coordinate system.",
  "draw": [
    {"type": "polygon", "points": [[0,0],[6,0],[2,5]], "stroke": "#333", "fill": "none"}
  ]
}
```

Now let me find the angle bisector.

```json
{
  "step_number": 2,
  "title": "Find angle bisector AD",
  "explanation": "Using the angle bisector theorem, D divides BC.",
  "draw": [
    {"type": "line", "from": [0,0], "to": [3.5,0], "stroke": "#2196F3"}
  ]
}
```
'''


def test_parse_solver_steps_extracts_json_blocks():
    steps = parse_solver_steps(SAMPLE_SOLVER_OUTPUT)
    assert len(steps) == 2


def test_parse_solver_steps_preserves_fields():
    steps = parse_solver_steps(SAMPLE_SOLVER_OUTPUT)
    assert steps[0]["step_number"] == 1
    assert steps[0]["title"] == "Place triangle ABC"
    assert len(steps[0]["draw"]) == 1
    assert steps[1]["step_number"] == 2


def test_parse_solver_steps_empty_input():
    steps = parse_solver_steps("")
    assert steps == []


def test_parse_solver_steps_no_json():
    steps = parse_solver_steps("Just some text with no JSON blocks.")
    assert steps == []


def test_parse_solver_steps_malformed_json():
    text = '```json\n{"step_number": 1, broken}\n```'
    steps = parse_solver_steps(text)
    assert steps == []


# --- Coordinate conversion tests ---

def test_extract_coords_polygon():
    instructions = [{"type": "polygon", "points": [[0, 0], [6, 0], [2, 5]]}]
    coords = _extract_coords(instructions)
    assert (0, 0) in coords
    assert (6, 0) in coords
    assert (2, 5) in coords


def test_extract_coords_mixed():
    instructions = [
        {"type": "point", "pos": [3, 4]},
        {"type": "line", "from": [0, 0], "to": [6, 0]},
        {"type": "circle", "center": [3, 3], "radius": 2},
    ]
    coords = _extract_coords(instructions)
    assert (3, 4) in coords
    assert (0, 0) in coords
    assert (6, 0) in coords
    # Circle expands to bounding box
    assert (1, 1) in coords
    assert (5, 5) in coords


def test_compute_layout_centers_geometry():
    coords = [(0, 0), (6, 0), (2, 5)]
    layout = _compute_layout(coords)
    # Width: 6 * 80 + 2 * 40 = 560
    assert layout["width"] == 560
    # Height: 5 * 80 + 2 * 40 = 480
    assert layout["height"] == 480


def test_math_to_svg_origin():
    """Math (0,0) should map to (PADDING, svg_h - PADDING)."""
    coords = [(0, 0), (6, 0), (0, 5)]
    layout = _compute_layout(coords)
    sx, sy = _math_to_svg(0, 0, layout)
    # At bottom-left of the padded area
    assert sx == 40.0  # PADDING
    assert sy == layout["svg_h"] - 40  # bottom minus PADDING


def test_convert_instructions_flips_y():
    """Higher math Y should produce lower SVG Y (Y-axis flip)."""
    instructions = [
        {"type": "point", "pos": [0, 0], "label": "A", "color": "#333"},
        {"type": "point", "pos": [0, 5], "label": "B", "color": "#333"},
    ]
    coords = _extract_coords(instructions)
    layout = _compute_layout(coords)
    converted = _convert_instructions_to_svg(instructions, layout)
    # B (y=5) should have smaller SVG y than A (y=0)
    assert converted[1]["pos"][1] < converted[0]["pos"][1]


def test_resolve_arc_angles_from_points():
    """Arc angles computed from from/to points should match geometry."""
    # Arc at origin, from point on +X axis to point on +Y axis
    # In math: from=0°, to=90° → in canvas (Y-flipped): from=0°, to=-90°
    instr = {
        "type": "arc", "center": [0, 0], "radius": 0.5,
        "from": [1, 0], "to": [0, 1], "stroke": "#F44336",
    }
    result = _resolve_arc_angles(instr)
    # Should have computed angles, no from/to keys
    assert "from" not in result
    assert "to" not in result
    assert "start_angle" in result
    assert "end_angle" in result
    # The sweep should be ~90 degrees (short arc)
    sweep = abs(result["end_angle"] - result["start_angle"])
    assert 85 < sweep < 95


def test_resolve_arc_angles_always_short_arc():
    """Arc should always take the short path (< 180 degrees)."""
    # Arc at origin, from +Y to -Y (two possible arcs: 180° each way)
    # Going via +X axis should be the short one picked
    instr = {
        "type": "arc", "center": [0, 0], "radius": 0.5,
        "from": [1, 0], "to": [-1, 0], "stroke": "#F44336",
    }
    result = _resolve_arc_angles(instr)
    sweep = abs(result["end_angle"] - result["start_angle"])
    assert sweep <= 181  # Should be ~180, not ~360


