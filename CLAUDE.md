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

**Visual Math Solver** is a geometry proof solver that streams step-by-step solutions with progressive SVG diagrams via Server-Sent Events.

### Two-Subagent Architecture

```
Browser (SSE) → FastAPI /solve → Orchestrator (Python)
                                    │
                                    ├─→ Solver Agent (LLM + GeoGebra MCP)
                                    │     Reasons step-by-step, outputs structured JSON
                                    │
                                    └─→ Renderer Agent (LLM + SVG Writer MCP)
                                          Creates fresh SVG per step from accumulated draw instructions
```

**Flow:** The Solver agent runs first, reasoning through the entire problem with GeoGebra and emitting structured JSON blocks (one per step). The Python orchestrator parses these, then for each step accumulates drawing instructions and invokes the Renderer agent to produce a fresh SVG. Each step's SVG is self-contained — Step 1 shows only the triangle, Step 2 shows triangle + bisector, etc.

### Key Modules

- **`main.py`** — FastAPI app. Lifespan context manages MCP subprocess lifecycle. `_solve_lock` serializes requests. Passes separate `geogebra_toolset` and `svgwriter_toolset` to the solver.
- **`solver/agent.py`** — `GeometrySolver` orchestrator with `_run_solver()` and `_run_renderer()` methods. `parse_solver_steps()` extracts JSON blocks from Solver output via regex. `_build_renderer_message()` serializes accumulated draw instructions for the Renderer.
- **`solver/tools.py`** — `solver_tool_filter()` (GeoGebra only) and `renderer_tool_filter()` (SVG Writer only) ensure each agent sees only its relevant tools.
- **`solver/prompts.py`** — `SOLVER_PROMPT` (step-by-step reasoning with GeoGebra, structured JSON output) and `RENDERER_PROMPT` (SVG creation from draw instructions).
- **`static/`** — Vanilla HTML/CSS/JS frontend. Two-panel layout (steps list + SVG viewer). Clicking a step shows that step's self-contained SVG. `sanitizeSVG()` strips scripts and event handlers before DOM injection.

### Provider Abstraction

Google ADK orchestrates both subagents; LiteLLM routes LLM calls to any provider. Model is configured via `MODEL_NAME` env var using LiteLLM format (e.g., `openai/gpt-4o`, `anthropic/claude-sonnet-4-20250514`). The corresponding API key env var must be set (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, etc.).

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

Coordinate conversion: `svg_x = math_x * 80 + 80`, `svg_y = 520 - math_y * 80` on a 600x600 canvas.

### MCP Response Structure

MCP tool responses are wrapped: `response["result"]["content"][0]["text"]`. The `_extract_svg_from_response` function in `agent.py` handles this unwrapping — a past bug source when the nesting was assumed to be flat.

## External Dependency

The SVG Writer MCP server lives in a separate repo (`svgwriter-mcp`), expected adjacent to this project or at the path in `SVGWRITER_MCP_PATH` env var. It must be cloned and `uv sync`'d separately.
