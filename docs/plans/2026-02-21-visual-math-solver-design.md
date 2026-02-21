# Visual Math Solver — Design Document

**Date:** 2026-02-21
**Status:** Approved

## Overview

A web-based geometry problem solver that breaks problems into step-by-step solutions with cumulative SVG visualizations. Uses Claude as the reasoning engine, GeoGebra MCP for mathematical calculations, and SVG Writer MCP for diagram rendering.

## Scope

**Supported problem types (v1):**
- Euclidean geometry: triangles, circles, angles, area/perimeter, congruence, similarity, Pythagorean theorem
- Coordinate geometry: distance, midpoint, slope, line equations, intersections

## Architecture

```
Browser (Web UI)  ──SSE──>  FastAPI Backend
                              │
                        Claude Agent (Anthropic SDK, tool_use)
                           /              \
                    GeoGebra MCP       SVG Writer MCP
                    (Node.js subprocess)  (Python subprocess)
                    Math calculations     SVG rendering
```

### Components

1. **FastAPI Backend** — Serves web UI, hosts `/solve` SSE endpoint
2. **Claude Agent** — Receives geometry question, breaks into steps, calls tools per step
3. **GeoGebra MCP** — Runs via `npx @gebrai/gebrai`, handles math (points, distances, angles, areas)
4. **SVG Writer MCP** — Runs via `uv run python main.py`, renders cumulative SVG diagrams
5. **Web UI** — Vanilla HTML/CSS/JS, two-panel layout (steps + visualization)

### Tool Flow Per Step

For each reasoning step, Claude:
1. Explains the step in natural language
2. Calls GeoGebra tools for calculations (create points, compute distances, etc.)
3. Calls SVG Writer tools to add to the cumulative diagram
4. Returns `{step_text, svg_string}` to the frontend via SSE

The SVG document is cumulative — each step adds elements to a single `doc_id`, so the diagram builds up progressively.

### MCP Integration

- Both MCPs connect via stdio (JSON-RPC) using the `mcp` Python SDK
- MCP tools are discovered at startup and translated into Anthropic tool definitions
- The agent's `call_tool()` dispatches to the appropriate MCP client
- Both MCP servers are managed as subprocesses by the FastAPI app

## Web UI

**Layout:** Two-panel (40/60 split)
- **Left panel:** Step list — streams in as produced, shows text explanations
- **Right panel:** SVG visualization — updates with each step, cumulative diagram
- Clicking a step highlights corresponding SVG elements

**Tech:** Vanilla HTML + CSS (flexbox) + JS (EventSource for SSE, SVG DOM injection)

## Error Handling

- GeoGebra calculation failure → Claude explains the error in the step text
- SVG Writer failure → text-only step (no diagram update)
- Claude API failure → error message in UI with retry button
- MCP subprocess crash → auto-restart with exponential backoff (max 3 retries)

## Project Structure

```
visual-math-solver/
├── main.py              # FastAPI app entry point
├── solver/
│   ├── agent.py         # Claude agent with tool orchestration
│   ├── mcp_client.py    # MCP client manager (starts/connects to both MCPs)
│   ├── tools.py         # Tool definitions bridging MCP → Anthropic format
│   └── prompts.py       # System prompt for the geometry solver agent
├── static/
│   ├── index.html       # Web UI
│   ├── style.css        # Styles
│   └── app.js           # SSE handling, SVG rendering, step navigation
├── pyproject.toml
└── docs/plans/
```

## Dependencies

- `fastapi` + `uvicorn` — web server
- `anthropic` — Claude API SDK
- `mcp` — MCP client SDK (Python)
- `npx @gebrai/gebrai` — GeoGebra MCP (Node.js, run as subprocess)
- `svgwriter-mcp` — SVG Writer MCP (Python, cloned locally or as dependency)
