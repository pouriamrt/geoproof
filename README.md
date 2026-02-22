# Visual Math Solver

A web-based geometry problem solver that breaks problems into step-by-step solutions with cumulative SVG visualizations. Uses Google ADK with LiteLLM for provider-agnostic LLM support, GeoGebra MCP for mathematical calculations, and SVG Writer MCP for diagram rendering.

## How it works

1. You enter a geometry question (e.g., "Find the area of a triangle with vertices at (0,0), (4,0), and (0,3)")
2. The LLM reasons through the problem step-by-step
3. For each step, it calls GeoGebra MCP tools for calculations and SVG Writer MCP tools to draw the diagram
4. Steps stream to a two-panel web UI: explanations on the left, live SVG visualization on the right
5. Click any step to see the diagram at that point in the solution

## Prerequisites

- Python >= 3.13 with [uv](https://docs.astral.sh/uv/)
- Node.js >= 18 (for GeoGebra MCP via npx)
- An API key for your chosen LLM provider (OpenAI, Anthropic, etc.)

## Setup

```bash
# Clone svgwriter-mcp adjacent to this project
cd ..
git clone https://github.com/pouriamrt/svgwriter-mcp.git
cd svgwriter-mcp && uv sync && cd ..

# Install dependencies
cd visual-math-solver
uv sync

# Configure your model and API key
cp .env.example .env
# Edit .env — set MODEL_NAME and the corresponding API key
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
                        Google ADK Agent (LiteLLM → any LLM provider)
                           /              \
                    GeoGebra MCP       SVG Writer MCP
                    (npx subprocess)   (uv subprocess)
                    Math calculations  SVG rendering
```

## Project Structure

```
visual-math-solver/
├── main.py              # FastAPI app, SSE /solve endpoint, McpToolset setup
├── solver/
│   ├── agent.py         # ADK agent with InMemoryRunner event streaming
│   ├── tools.py         # Tool filtering (exclude_tool_filter predicate)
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
| `MODEL_NAME` | No | LiteLLM model string (default: `openai/gpt-4o`). Examples: `anthropic/claude-sonnet-4-20250514`, `groq/llama3-70b-8192` |
| `OPENAI_API_KEY` | If using OpenAI | Your OpenAI API key |
| `ANTHROPIC_API_KEY` | If using Anthropic | Your Anthropic API key |
| `SVGWRITER_MCP_PATH` | No | Path to svgwriter-mcp (defaults to `../svgwriter-mcp`) |
