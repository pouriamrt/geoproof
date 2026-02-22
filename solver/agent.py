import math
import re
import json
import logging
from typing import AsyncGenerator

from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import InMemoryRunner
from google.adk.tools.mcp_tool import McpToolset
from google.genai import types

from solver.prompts import SOLVER_PROMPT

logger = logging.getLogger(__name__)

MAX_ITERATIONS = 30
_JSON_BLOCK_RE = re.compile(r"```json\s*\n(.*?)\n\s*```", re.DOTALL)


def parse_solver_steps(text: str) -> list[dict]:
    """Extract structured step JSON blocks from Solver agent output."""
    steps = []
    for match in _JSON_BLOCK_RE.finditer(text):
        try:
            parsed = json.loads(match.group(1))
            if isinstance(parsed, dict) and "step_number" in parsed:
                steps.append(parsed)
        except (json.JSONDecodeError, TypeError):
            continue
    return steps



SCALE = 80  # pixels per math unit
PADDING = 40  # pixels of padding around the geometry


def _extract_coords(instructions: list[dict]) -> list[tuple[float, float]]:
    """Extract all coordinate pairs from draw instructions (math coords)."""
    coords = []
    for instr in instructions:
        t = instr.get("type", "")
        if t == "polygon":
            coords.extend(tuple(p) for p in instr.get("points", []))
        elif t == "point":
            coords.append(tuple(instr.get("pos", [0, 0])))
        elif t == "line":
            coords.append(tuple(instr.get("from", [0, 0])))
            coords.append(tuple(instr.get("to", [0, 0])))
        elif t in ("arc", "circle"):
            cx, cy = instr.get("center", [0, 0])
            r = instr.get("radius", 0)
            coords.append((cx - r, cy - r))
            coords.append((cx + r, cy + r))
    return coords


def _compute_layout(coords: list[tuple[float, float]]) -> dict:
    """Compute SVG dimensions and offset from math coordinates.

    Returns dict with width, height, offset_x, offset_y for converting
    math coords to SVG coords, plus a viewBox string.
    """
    if not coords:
        return {"width": 600, "height": 600, "offset_x": 300, "offset_y": 300,
                "viewBox": "0 0 600 600"}

    xs = [c[0] for c in coords]
    ys = [c[1] for c in coords]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)

    # SVG dimensions from math bounding box
    math_w = max_x - min_x or 1
    math_h = max_y - min_y or 1
    svg_w = math_w * SCALE + 2 * PADDING
    svg_h = math_h * SCALE + 2 * PADDING

    # Offset: maps math min to PADDING in SVG
    offset_x = PADDING - min_x * SCALE
    offset_y = PADDING - min_y * SCALE  # pre-flip offset

    return {
        "width": int(svg_w),
        "height": int(svg_h),
        "offset_x": offset_x,
        "offset_y": offset_y,
        "min_y": min_y,
        "max_y": max_y,
        "svg_h": svg_h,
    }


def _math_to_svg(x: float, y: float, layout: dict) -> tuple[float, float]:
    """Convert math coordinates to SVG coordinates (Y-flipped, scaled)."""
    svg_x = x * SCALE + layout["offset_x"]
    svg_y = layout["svg_h"] - (y * SCALE + layout["offset_y"])
    return (round(svg_x, 1), round(svg_y, 1))


def _resolve_arc_angles(instr: dict) -> dict:
    """Compute arc start/end angles in canvas convention from point references.

    The solver outputs arcs as:
      {"type": "arc", "center": [cx,cy], "from": [x1,y1], "to": [x2,y2], ...}

    We compute the angles of the two rays (center→from, center→to) using atan2,
    then output start_angle/end_angle in canvas degrees (Y-down, CW-positive).
    Falls back to raw start_angle/end_angle if from/to aren't provided.
    """
    c = dict(instr)
    center = c.get("center", [0, 0])
    cx, cy = center

    from_pt = c.get("from")
    to_pt = c.get("to")

    if from_pt and to_pt:
        # Compute angles in math convention (Y-up, CCW from +X)
        angle_from = math.atan2(from_pt[1] - cy, from_pt[0] - cx)
        angle_to = math.atan2(to_pt[1] - cy, to_pt[0] - cx)

        # Convert to canvas convention: negate for Y-flip
        canvas_from = -angle_from
        canvas_to = -angle_to

        # Ensure we sweep the short arc (< 180 degrees) clockwise
        sweep = (canvas_to - canvas_from) % (2 * math.pi)
        if sweep > math.pi:
            # Swap to get the short arc
            canvas_from, canvas_to = canvas_to, canvas_from

        c["start_angle"] = round(math.degrees(canvas_from), 1)
        c["end_angle"] = round(math.degrees(canvas_to), 1)
        # Clean up point references (frontend doesn't need them)
        c.pop("from", None)
        c.pop("to", None)
    elif "start_angle" in c and "end_angle" in c:
        # Legacy fallback: convert raw math angles to canvas convention
        start = c["start_angle"]
        end = c["end_angle"]
        c["start_angle"] = round(-end, 1)
        c["end_angle"] = round(-start, 1)

    return c


def _convert_instructions_to_svg(instructions: list[dict], layout: dict) -> list[dict]:
    """Convert all math coordinates in draw instructions to pixel coordinates."""
    converted = []
    for instr in instructions:
        c = dict(instr)  # shallow copy
        t = c.get("type", "")

        if t == "polygon":
            c["points"] = [list(_math_to_svg(p[0], p[1], layout))
                           for p in c.get("points", [])]
        elif t == "point":
            pos = c.get("pos", [0, 0])
            c["pos"] = list(_math_to_svg(pos[0], pos[1], layout))
        elif t == "line":
            f = c.get("from", [0, 0])
            to = c.get("to", [0, 0])
            c["from"] = list(_math_to_svg(f[0], f[1], layout))
            c["to"] = list(_math_to_svg(to[0], to[1], layout))
        elif t == "arc":
            # Compute angles from point references BEFORE converting coords
            c = _resolve_arc_angles(c)
            center = c.get("center", [0, 0])
            c["center"] = list(_math_to_svg(center[0], center[1], layout))
            c["radius"] = round(c.get("radius", 0) * SCALE, 1)
        elif t == "circle":
            center = c.get("center", [0, 0])
            c["center"] = list(_math_to_svg(center[0], center[1], layout))
            c["radius"] = round(c.get("radius", 0) * SCALE, 1)

        converted.append(c)
    return converted



class GeometrySolver:
    """Geometry solver: Solver agent reasons with GeoGebra, frontend renders via Canvas."""

    def __init__(
        self,
        geogebra_toolset: McpToolset,
        model: str = "openai/gpt-4o",
    ):
        self.geogebra_toolset = geogebra_toolset
        self.model = model

    async def _run_solver(self, question: str) -> str:
        """Run the Solver agent and return its full text output."""
        # Log available GeoGebra tools before starting
        try:
            tools = await self.geogebra_toolset.get_tools(readonly_context=None)
            tool_names = [t.name for t in tools]
            logger.info("Solver sees %d GeoGebra tools: %s", len(tool_names), tool_names)
        except Exception as e:
            logger.error("Failed to discover GeoGebra tools: %s", e)

        agent = LlmAgent(
            model=LiteLlm(model=self.model),
            name="geometry_solver",
            description="Solves geometry problems step-by-step with GeoGebra.",
            instruction=SOLVER_PROMPT,
            tools=[self.geogebra_toolset],
        )

        runner = InMemoryRunner(agent=agent, app_name="solver_agent")
        session = await runner.session_service.create_session(
            app_name="solver_agent", user_id="user",
        )

        user_message = types.Content(
            role="user",
            parts=[types.Part(text=question)],
        )

        full_text = []
        try:
            async for event in runner.run_async(
                user_id="user",
                session_id=session.id,
                new_message=user_message,
            ):
                if event.get_function_calls() or event.get_function_responses():
                    fn_calls = event.get_function_calls()
                    if fn_calls:
                        logger.info("Solver tool calls: %s", [c.name for c in fn_calls])
                    continue

                if event.partial:
                    continue

                if event.content and event.content.parts:
                    for part in event.content.parts:
                        if part.text and not part.thought:
                            full_text.append(part.text)
        finally:
            agent.tools = []
            await runner.close()

        return "\n".join(full_text)

    async def solve(self, question: str) -> AsyncGenerator[dict, None]:
        """
        Solve a geometry question with progressive Canvas diagrams.

        Yields dicts:
          {"type": "step", "step_number": int, "title": str, "text": str,
           "draw": list[dict], "width": int, "height": int}
          {"type": "error", "message": str}
          {"type": "done"}
        """
        try:
            # Run Solver agent to get all steps
            logger.info("Starting Solver agent...")
            solver_output = await self._run_solver(question)
            logger.info("Solver output length: %d chars", len(solver_output))

            steps = parse_solver_steps(solver_output)
            if not steps:
                yield {"type": "error", "message": "Solver produced no structured steps."}
                yield {"type": "done"}
                return

            logger.info("Parsed %d steps from Solver output", len(steps))

            # Collect ALL draw instructions from ALL steps to compute layout
            all_math_draws = []
            for step in steps:
                all_math_draws.extend(step.get("draw", []))

            # Compute layout once from ALL coordinates (consistent framing)
            all_coords = _extract_coords(all_math_draws)
            layout = _compute_layout(all_coords)
            logger.info("Layout: %dx%d, offset=(%.1f, %.1f)",
                        layout["width"], layout["height"],
                        layout["offset_x"], layout["offset_y"])

            # For each step, accumulate draw instructions and send to frontend
            all_draw_instructions = []

            for step in steps:
                step_num = step.get("step_number", 0)
                title = step.get("title", f"Step {step_num}")
                explanation = step.get("explanation", "")
                new_draws = step.get("draw", [])

                all_draw_instructions.extend(new_draws)

                # Convert accumulated math coords to pixel coords
                pixel_instructions = _convert_instructions_to_svg(
                    all_draw_instructions, layout)

                logger.info("Step %d: %d total draw instructions",
                            step_num, len(all_draw_instructions))

                yield {
                    "type": "step",
                    "step_number": step_num,
                    "title": title,
                    "text": explanation,
                    "draw": pixel_instructions,
                    "width": layout["width"],
                    "height": layout["height"],
                }

        except Exception as e:
            logger.exception("Solve error")
            yield {"type": "error", "message": str(e)}

        yield {"type": "done"}
