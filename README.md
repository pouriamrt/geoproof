# Visual Math Solver

A web-based geometry problem solver that breaks problems into step-by-step solutions with cumulative SVG visualizations. Uses Claude as the reasoning engine, GeoGebra MCP for mathematical calculations, and SVG Writer MCP for diagram rendering.

## How it works

1. You enter a geometry question (e.g., "Find the area of a triangle with vertices at (0,0), (4,0), and (0,3)")
2. Claude reasons through the problem step-by-step
3. For each step, it calls GeoGebra MCP tools for calculations and SVG Writer MCP tools to draw the diagram
4. Steps stream to a two-panel web UI: explanations on the left, live SVG visualization on the right
5. Click any step to see the diagram at that point in the solution

## Prerequisites

- Python >= 3.13 with [uv](https://docs.astral.sh/uv/)
- Node.js >= 18 (for GeoGebra MCP via npx)
- An [Anthropic API key](https://console.anthropic.com/)

## Setup

```bash
# Clone svgwriter-mcp adjacent to this project
cd ..
git clone https://github.com/pouriamrt/svgwriter-mcp.git
cd svgwriter-mcp && uv sync && cd ..

# Install dependencies
cd visual-math-solver
uv sync

# Set your API key
cp .env.example .env
# Edit .env and add your ANTHROPIC_API_KEY
```

## Run

```bash
uv run python main.py
```

Open [http://localhost:8000](http://localhost:8000) in your browser.

## Architecture

```
Browser (Web UI)  ──SSE──>  FastAPI Backend
                              │
                        Claude Agent (Anthropic SDK, tool_use)
                           /              \
                    GeoGebra MCP       SVG Writer MCP
                    (npx subprocess)   (uv subprocess)
                    Math calculations  SVG rendering
```

## Project Structure

```
visual-math-solver/
├── main.py              # FastAPI app, SSE /solve endpoint
├── solver/
│   ├── agent.py         # Claude agent with tool orchestration
│   ├── mcp_client.py    # Dual MCP server connections + tool routing
│   ├── tools.py         # Tool filtering (curates MCP tools for the agent)
│   └── prompts.py       # System prompt for geometry solving
├── static/
│   ├── index.html       # Two-panel web UI
│   ├── style.css        # Styles
│   └── app.js           # SSE handling, SVG rendering, step navigation
└── tests/
```

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `ANTHROPIC_API_KEY` | Yes | Your Anthropic API key |
| `SVGWRITER_MCP_PATH` | No | Path to svgwriter-mcp (defaults to `../svgwriter-mcp`) |
