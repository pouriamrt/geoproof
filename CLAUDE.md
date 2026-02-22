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
uv run pytest tests/test_agent.py::test_parse_steps_multiple -v
```

Tests run without MCP servers or API keys — they use mocked transports.

## Architecture

**Visual Math Solver** is a geometry problem solver that streams step-by-step solutions with SVG diagrams via Server-Sent Events.

### Request Flow

```
Browser (SSE) → FastAPI /solve → Google ADK LlmAgent (LiteLLM) → MCP tool servers
                                                                    ├── GeoGebra (npx @gebrai/gebrai) — math calculations
                                                                    └── SVG Writer (uv run svgwriter-mcp) — diagram rendering
```

The agent iterates: explain step → compute with GeoGebra → draw with SVG Writer → snapshot → yield SSE event. A single SVG document accumulates across all steps (reuses `doc_id`).

### Key Modules

- **`main.py`** — FastAPI app. Lifespan context manages MCP subprocess lifecycle. `_solve_lock` serializes requests. Ctrl+C handler with 5-second timeout prevents shutdown freeze.
- **`solver/agent.py`** — `solve()` async generator drives ADK's `InMemoryRunner`, parses "Step N:" markers from LLM output, extracts SVG from MCP tool responses (JSON wrapped in `result.content[].text`).
- **`solver/tools.py`** — `exclude_tool_filter()` predicate hides 40+ irrelevant MCP tools from the LLM (animations, benchmarks, templates, file I/O).
- **`solver/prompts.py`** — System prompt defining the step-by-step workflow, tool usage patterns, and SVG styling conventions (colors, coordinate scaling, labels).
- **`static/`** — Vanilla HTML/CSS/JS frontend. Two-panel layout (steps list + SVG viewer). `sanitizeSVG()` strips scripts and event handlers before DOM injection.

### Provider Abstraction

Google ADK orchestrates the agent; LiteLLM routes LLM calls to any provider. Model is configured via `MODEL_NAME` env var using LiteLLM format (e.g., `openai/gpt-4o`, `anthropic/claude-sonnet-4-20250514`). The corresponding API key env var must be set (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, etc.).

### MCP Response Structure

MCP tool responses are wrapped: `response["result"]["content"][0]["text"]`. The `_extract_svg_from_response` function in `agent.py` handles this unwrapping — a past bug source when the nesting was assumed to be flat.

## External Dependency

The SVG Writer MCP server lives in a separate repo (`svgwriter-mcp`), expected adjacent to this project or at the path in `SVGWRITER_MCP_PATH` env var. It must be cloned and `uv sync`'d separately.
