import re
import json
import logging
from typing import AsyncGenerator

from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import InMemoryRunner
from google.adk.tools.mcp_tool import McpToolset
from google.genai import types

from solver.prompts import SOLVER_PROMPT, RENDERER_PROMPT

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


def _extract_svg_from_response(resp: types.FunctionResponse) -> str | None:
    """Extract SVG string from a get_svg_string function response."""
    if not resp.response:
        return None

    content = resp.response.get("content") or resp.response.get("result")
    if not content:
        return None

    for item in content:
        text = item.get("text") if isinstance(item, dict) else getattr(item, "text", None)
        if not text:
            continue
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict) and parsed.get("status") == "ok":
                return parsed.get("svg")
        except (json.JSONDecodeError, TypeError):
            continue

    return None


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


def _convert_instructions_to_svg(instructions: list[dict], layout: dict) -> list[dict]:
    """Convert all math coordinates in draw instructions to SVG coordinates."""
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
        elif t in ("arc", "circle"):
            center = c.get("center", [0, 0])
            c["center"] = list(_math_to_svg(center[0], center[1], layout))
            c["radius"] = round(c.get("radius", 0) * SCALE, 1)

        converted.append(c)
    return converted


def _build_renderer_message(
    all_draw_instructions: list[dict],
    current_step: int,
    layout: dict,
) -> str:
    """Build the message to send to the Renderer agent."""
    svg_instructions = _convert_instructions_to_svg(all_draw_instructions, layout)
    return json.dumps({
        "current_step": current_step,
        "width": layout["width"],
        "height": layout["height"],
        "instructions": svg_instructions,
    }, indent=2)


def _ensure_viewbox(svg: str, layout: dict) -> str:
    """Ensure the SVG has correct width, height, and viewBox attributes."""
    if not svg:
        return svg
    w, h = layout["width"], layout["height"]
    # Strip existing width, height, viewBox attributes
    svg = re.sub(r'\s+width="[^"]*"', '', svg, count=1)
    svg = re.sub(r'\s+height="[^"]*"', '', svg, count=1)
    svg = re.sub(r'\s+viewBox="[^"]*"', '', svg, count=1)
    # Inject our computed attributes right after <svg
    svg = svg.replace(
        "<svg",
        f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}"',
        1,
    )
    return svg


class GeometrySolver:
    """Two-subagent geometry solver: Solver (reasoning) + Renderer (SVG)."""

    def __init__(
        self,
        geogebra_toolset: McpToolset,
        svgwriter_toolset: McpToolset,
        model: str = "openai/gpt-4o",
    ):
        self.geogebra_toolset = geogebra_toolset
        self.svgwriter_toolset = svgwriter_toolset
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

    async def _run_renderer(self, draw_message: str) -> str | None:
        """Run the Renderer agent and return the SVG string."""
        agent = LlmAgent(
            model=LiteLlm(model=self.model),
            name="svg_renderer",
            description="Renders geometry diagrams as SVG.",
            instruction=RENDERER_PROMPT,
            tools=[self.svgwriter_toolset],
        )

        runner = InMemoryRunner(agent=agent, app_name="renderer_agent")
        session = await runner.session_service.create_session(
            app_name="renderer_agent", user_id="user",
        )

        user_message = types.Content(
            role="user",
            parts=[types.Part(text=draw_message)],
        )

        svg_result = None
        try:
            async for event in runner.run_async(
                user_id="user",
                session_id=session.id,
                new_message=user_message,
            ):
                fn_responses = event.get_function_responses()
                if fn_responses:
                    for resp in fn_responses:
                        if resp.name == "get_svg_string":
                            svg = _extract_svg_from_response(resp)
                            if svg:
                                svg_result = svg
                                logger.info("Renderer SVG captured (%d chars)", len(svg))
                    continue

                if event.get_function_calls():
                    fn_calls = event.get_function_calls()
                    logger.info("Renderer tool calls: %s", [c.name for c in fn_calls])
                    continue

                if event.partial:
                    continue
        finally:
            agent.tools = []
            await runner.close()

        return svg_result

    async def solve(self, question: str) -> AsyncGenerator[dict, None]:
        """
        Solve a geometry question with progressive SVG diagrams.

        Yields dicts:
          {"type": "step", "step_number": int, "title": str, "text": str, "svg": str | None}
          {"type": "error", "message": str}
          {"type": "done"}
        """
        try:
            # Phase 1: Run Solver agent to get all steps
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

            # Phase 2: For each step, accumulate draw instructions and render
            all_draw_instructions = []

            for step in steps:
                step_num = step.get("step_number", 0)
                title = step.get("title", f"Step {step_num}")
                explanation = step.get("explanation", "")
                new_draws = step.get("draw", [])

                # Tag new instructions with step number
                for instr in new_draws:
                    instr["_step"] = step_num
                all_draw_instructions.extend(new_draws)

                # Render progressive SVG
                svg = None
                if all_draw_instructions:
                    draw_msg = _build_renderer_message(
                        all_draw_instructions, step_num, layout)
                    logger.info("Rendering step %d (%d total instructions)...",
                                step_num, len(all_draw_instructions))
                    svg = await self._run_renderer(draw_msg)
                    if svg:
                        svg = _ensure_viewbox(svg, layout)

                yield {
                    "type": "step",
                    "step_number": step_num,
                    "title": title,
                    "text": explanation,
                    "svg": svg,
                }

        except Exception as e:
            logger.exception("Solve error")
            yield {"type": "error", "message": str(e)}

        yield {"type": "done"}
