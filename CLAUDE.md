# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install dependencies
uv sync

# Run development server (http://localhost:8000)
uv run python main.py

# Run all tests
uv run pytest tests/ -v

# Run a single test file
uv run pytest tests/test_agent.py -v

# Run a single test
uv run pytest tests/test_agent.py::test_parse_solver_steps_extracts_json_blocks -v
```

Tests run without MCP servers or API keys — they use mocked transports.

## Architecture

**Visual Math Solver** is a geometry proof solver that streams step-by-step solutions with progressive Canvas diagrams via Server-Sent Events.

### Solver + Canvas Architecture

```
Browser (SSE) → FastAPI /solve → Orchestrator (Python)
                                    │
                                    └─→ Solver Agent (LLM + GeoGebra MCP)
                                          Reasons step-by-step, outputs structured JSON
                                          │
                                    Python converts math→pixel coords
                                          │
                                    SSE streams draw instructions → Browser Canvas 2D
```

**Flow:** The Solver agent reasons through the entire problem with GeoGebra and emits structured JSON blocks (one per step). The Python orchestrator parses these, accumulates draw instructions per step, converts math coordinates to pixel coordinates, and streams the instructions to the frontend via SSE. The browser renders each step deterministically on an HTML Canvas using the Canvas 2D API.

### Key Modules

- **`main.py`** — FastAPI app. Lifespan context manages the GeoGebra MCP subprocess. `_solve_lock` serializes requests.
- **`solver/agent.py`** — `GeometrySolver` orchestrator with `_run_solver()`. `parse_solver_steps()` extracts JSON blocks from Solver output via regex. Coordinate conversion functions (`_math_to_svg`, `_convert_instructions_to_svg`) transform math coords to pixel coords.
- **`solver/tools.py`** — `solver_tool_filter()` keeps GeoGebra computation tools; blocks excluded utility tools.
- **`solver/prompts.py`** — `SOLVER_PROMPT` defines step-by-step reasoning with GeoGebra and structured JSON output.
- **`static/`** — Vanilla HTML/CSS/JS frontend. Two-panel layout (steps list + Canvas viewer). `renderToCanvas()` draws instructions deterministically via Canvas 2D API. Clicking a step re-renders that step's accumulated instructions.

### Provider Abstraction

Google ADK orchestrates the Solver agent; LiteLLM routes LLM calls to any provider. Model is configured via `MODEL_NAME` env var using LiteLLM format (e.g., `openai/gpt-4o`, `anthropic/claude-sonnet-4-20250514`). The corresponding API key env var must be set (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, etc.).

### Solver Output Format

The Solver emits fenced JSON code blocks that the orchestrator parses:
```json
{
  "step_number": 1,
  "title": "Construct triangle ABC",
  "explanation": "We place triangle ABC...",
  "draw": [
    {"type": "polygon", "points": [[x1,y1],[x2,y2],[x3,y3]], "stroke": "#333", "fill": "none"},
    {"type": "point", "pos": [x,y], "label": "A", "color": "#333"}
  ]
}
```

Coordinate conversion: `pixel_x = math_x * SCALE + offset_x`, `pixel_y = svg_h - (math_y * SCALE + offset_y)`. Layout is computed dynamically from the bounding box of all draw instructions across all steps.

### Draw Instruction Types

The Canvas renderer supports these instruction types (all coordinates in pixels after conversion):
- **polygon** — `points`, `stroke`, `fill`, `stroke_width`
- **point** — `pos`, `label`, `color`
- **line** — `from`, `to`, `stroke`, `stroke_width`
- **arc** — `center`, `radius`, `start_angle`, `end_angle`, `stroke`
- **circle** — `center`, `radius`, `stroke`, `fill`
