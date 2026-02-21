# Visual Math Solver — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a web-based geometry solver that breaks problems into step-by-step solutions with cumulative SVG visualizations, using GeoGebra MCP for calculations and SVG Writer MCP for rendering.

**Architecture:** FastAPI backend streams steps via SSE. A Claude agent receives the geometry question, reasons step-by-step, calls GeoGebra MCP tools for mathematical calculations, calls SVG Writer MCP tools to build cumulative diagrams, and emits `{step_text, svg_string}` events. Vanilla HTML/CSS/JS frontend renders steps on the left, live SVG on the right.

**Tech Stack:** Python 3.13, FastAPI, uvicorn, anthropic SDK, mcp SDK, svgwrite/cairosvg (via SVG Writer MCP), Node.js (for GeoGebra MCP via npx)

---

## Prerequisites

- Python >= 3.13 with `uv`
- Node.js >= 18 with `npm`/`npx`
- `ANTHROPIC_API_KEY` environment variable set
- Clone svgwriter-mcp adjacent to this project:
  ```bash
  cd /c/Users/pouri/Python/AI/Test
  git clone https://github.com/pouriamrt/svgwriter-mcp.git
  cd svgwriter-mcp && uv sync
  ```

---

## Task 1: Project Setup & Dependencies

**Files:**
- Modify: `pyproject.toml`
- Create: `solver/__init__.py`
- Create: `tests/__init__.py`

**Step 1: Update pyproject.toml with dependencies**

```toml
[project]
name = "visual-math-solver"
version = "0.1.0"
description = "Geometry problem solver with step-by-step SVG visualization"
readme = "README.md"
requires-python = ">=3.13"
dependencies = [
    "fastapi>=0.115.0",
    "uvicorn>=0.34.0",
    "anthropic>=0.52.0",
    "mcp>=1.0.0",
    "python-dotenv>=1.0.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0.0",
    "pytest-asyncio>=0.25.0",
    "httpx>=0.28.0",
]
```

**Step 2: Create directory structure**

```bash
mkdir -p solver static tests
touch solver/__init__.py tests/__init__.py
```

**Step 3: Install dependencies**

```bash
uv sync
uv sync --extra dev
```

**Step 4: Create .env file (user fills in API key)**

Create `.env`:
```
ANTHROPIC_API_KEY=your-key-here
```

Add `.env` to `.gitignore`.

**Step 5: Commit**

```bash
git add pyproject.toml solver/__init__.py tests/__init__.py .gitignore
git commit -m "feat: set up project structure and dependencies"
```

---

## Task 2: MCP Client Manager

**Files:**
- Create: `solver/mcp_client.py`
- Create: `tests/test_mcp_client.py`

**Step 1: Write the test for MCPClientManager**

```python
# tests/test_mcp_client.py
import pytest
from solver.mcp_client import MCPClientManager

def test_manager_initializes_with_no_sessions():
    manager = MCPClientManager()
    assert manager.geogebra_session is None
    assert manager.svgwriter_session is None

def test_manager_has_connect_and_cleanup():
    manager = MCPClientManager()
    assert callable(getattr(manager, "connect", None))
    assert callable(getattr(manager, "cleanup", None))

def test_manager_has_call_tool():
    manager = MCPClientManager()
    assert callable(getattr(manager, "call_tool", None))
```

**Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_mcp_client.py -v
```

Expected: FAIL — `solver.mcp_client` doesn't exist yet.

**Step 3: Implement MCPClientManager**

```python
# solver/mcp_client.py
import os
import logging
from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

logger = logging.getLogger(__name__)


class MCPClientManager:
    """Manages connections to GeoGebra and SVG Writer MCP servers."""

    def __init__(self):
        self.geogebra_session: ClientSession | None = None
        self.svgwriter_session: ClientSession | None = None
        self._exit_stack = AsyncExitStack()
        self._tool_to_server: dict[str, str] = {}

    async def connect(
        self,
        svgwriter_path: str,
        geogebra_command: str = "npx",
        geogebra_args: list[str] | None = None,
    ):
        """Start and connect to both MCP servers."""
        if geogebra_args is None:
            geogebra_args = ["@gebrai/gebrai"]

        # Connect to GeoGebra MCP
        logger.info("Connecting to GeoGebra MCP...")
        geogebra_params = StdioServerParameters(
            command=geogebra_command,
            args=geogebra_args,
            env=None,
        )
        geogebra_transport = await self._exit_stack.enter_async_context(
            stdio_client(geogebra_params)
        )
        self.geogebra_session = await self._exit_stack.enter_async_context(
            ClientSession(geogebra_transport[0], geogebra_transport[1])
        )
        await self.geogebra_session.initialize()
        logger.info("GeoGebra MCP connected.")

        # Connect to SVG Writer MCP
        logger.info("Connecting to SVG Writer MCP...")
        svgwriter_params = StdioServerParameters(
            command="uv",
            args=["run", "python", os.path.join(svgwriter_path, "main.py")],
            cwd=svgwriter_path,
            env=None,
        )
        svgwriter_transport = await self._exit_stack.enter_async_context(
            stdio_client(svgwriter_params)
        )
        self.svgwriter_session = await self._exit_stack.enter_async_context(
            ClientSession(svgwriter_transport[0], svgwriter_transport[1])
        )
        await self.svgwriter_session.initialize()
        logger.info("SVG Writer MCP connected.")

        # Build tool→server routing map
        await self._build_tool_map()

    async def _build_tool_map(self):
        """Map each tool name to its server for routing."""
        self._tool_to_server.clear()

        if self.geogebra_session:
            result = await self.geogebra_session.list_tools()
            for tool in result.tools:
                self._tool_to_server[tool.name] = "geogebra"

        if self.svgwriter_session:
            result = await self.svgwriter_session.list_tools()
            for tool in result.tools:
                self._tool_to_server[tool.name] = "svgwriter"

    async def list_all_tools(self) -> list[dict]:
        """List tools from both servers in Anthropic API format."""
        tools = []

        if self.geogebra_session:
            result = await self.geogebra_session.list_tools()
            for tool in result.tools:
                tools.append({
                    "name": tool.name,
                    "description": tool.description or "",
                    "input_schema": tool.inputSchema,
                })

        if self.svgwriter_session:
            result = await self.svgwriter_session.list_tools()
            for tool in result.tools:
                tools.append({
                    "name": tool.name,
                    "description": tool.description or "",
                    "input_schema": tool.inputSchema,
                })

        return tools

    async def call_tool(self, tool_name: str, arguments: dict) -> str:
        """Route a tool call to the correct MCP server and return the text result."""
        server = self._tool_to_server.get(tool_name)
        if server is None:
            return f"Error: Unknown tool '{tool_name}'"

        session = (
            self.geogebra_session if server == "geogebra"
            else self.svgwriter_session
        )

        result = await session.call_tool(tool_name, arguments)

        # Extract text content from MCP result
        parts = []
        for block in result.content:
            if hasattr(block, "text"):
                parts.append(block.text)
        return "\n".join(parts) if parts else ""

    async def cleanup(self):
        """Shut down both MCP server subprocesses."""
        await self._exit_stack.aclose()
        self.geogebra_session = None
        self.svgwriter_session = None
```

**Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_mcp_client.py -v
```

Expected: PASS

**Step 5: Commit**

```bash
git add solver/mcp_client.py tests/test_mcp_client.py
git commit -m "feat: add MCP client manager for dual-server connections"
```

---

## Task 3: Tool Filtering

**Files:**
- Create: `solver/tools.py`
- Create: `tests/test_tools.py`

**Step 1: Write tests for tool filtering**

We only expose a curated subset of tools to Claude (no performance benchmarks, animation, etc.).

```python
# tests/test_tools.py
from solver.tools import filter_tools_for_agent

MOCK_TOOLS = [
    {"name": "geogebra_create_point", "description": "Create a point", "input_schema": {}},
    {"name": "geogebra_export_svg", "description": "Export SVG", "input_schema": {}},
    {"name": "performance_benchmark", "description": "Run benchmark", "input_schema": {}},
    {"name": "echo", "description": "Echo message", "input_schema": {}},
    {"name": "ping", "description": "Ping", "input_schema": {}},
    {"name": "create_document", "description": "Create SVG doc", "input_schema": {}},
    {"name": "add_circle", "description": "Add circle", "input_schema": {}},
    {"name": "get_svg_string", "description": "Get SVG string", "input_schema": {}},
    {"name": "save_file", "description": "Save to disk", "input_schema": {}},
]

def test_filters_out_performance_tools():
    result = filter_tools_for_agent(MOCK_TOOLS)
    names = [t["name"] for t in result]
    assert "performance_benchmark" not in names

def test_filters_out_utility_tools():
    result = filter_tools_for_agent(MOCK_TOOLS)
    names = [t["name"] for t in result]
    assert "echo" not in names
    assert "ping" not in names

def test_keeps_geometry_tools():
    result = filter_tools_for_agent(MOCK_TOOLS)
    names = [t["name"] for t in result]
    assert "geogebra_create_point" in names
    assert "create_document" in names
    assert "add_circle" in names

def test_keeps_svg_export_tools():
    result = filter_tools_for_agent(MOCK_TOOLS)
    names = [t["name"] for t in result]
    assert "get_svg_string" in names

def test_filters_out_save_file():
    result = filter_tools_for_agent(MOCK_TOOLS)
    names = [t["name"] for t in result]
    assert "save_file" not in names
```

**Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_tools.py -v
```

**Step 3: Implement tool filtering**

```python
# solver/tools.py

# Tools to exclude from the agent (utility, performance, file I/O)
EXCLUDED_TOOLS = {
    # GeoGebra utility/diagnostic
    "echo", "ping", "server_info",
    "geogebra_instance_status",
    # GeoGebra performance
    "performance_get_stats", "performance_get_pool_stats",
    "performance_warm_up_pool", "performance_clear_metrics",
    "performance_benchmark",
    # GeoGebra animation (not needed for static step-by-step)
    "geogebra_create_slider", "geogebra_animate_parameter",
    "geogebra_trace_object", "geogebra_start_animation",
    "geogebra_stop_animation", "geogebra_animation_status",
    "geogebra_export_animation", "geogebra_animation_demo",
    # GeoGebra educational templates (we handle our own step logic)
    "geogebra_list_educational_templates",
    "geogebra_load_educational_template",
    "geogebra_create_lesson_plan",
    # GeoGebra exports we don't need (we use SVG Writer for rendering)
    "geogebra_export_png", "geogebra_export_svg", "geogebra_export_pdf",
    # SVG Writer file I/O (we get SVG strings, not files)
    "save_file",
    # SVG Writer preview (we handle rendering in the browser)
    "get_svg_preview",
    # SVG Writer patterns (not needed for geometry)
    "add_grid_pattern", "add_checkerboard_pattern",
    "add_dot_grid_pattern", "add_concentric_circles_pattern",
    # SVG Writer gradients (not needed for geometry diagrams)
    "add_linear_gradient", "add_radial_gradient", "list_gradients",
}


def filter_tools_for_agent(tools: list[dict]) -> list[dict]:
    """Filter tool list to only include tools useful for geometry solving."""
    return [t for t in tools if t["name"] not in EXCLUDED_TOOLS]
```

**Step 4: Run tests**

```bash
uv run pytest tests/test_tools.py -v
```

Expected: PASS

**Step 5: Commit**

```bash
git add solver/tools.py tests/test_tools.py
git commit -m "feat: add tool filtering for agent-relevant tools"
```

---

## Task 4: System Prompt

**Files:**
- Create: `solver/prompts.py`

**Step 1: Write the geometry solver system prompt**

```python
# solver/prompts.py

SYSTEM_PROMPT = """You are a geometry problem solver. You solve problems step-by-step, calculating with GeoGebra tools and building a cumulative SVG diagram with SVG Writer tools.

## Your Workflow

For EVERY problem, follow this exact sequence:

### Setup Phase
1. Call `create_document` with width="600px" height="600px" to create the SVG canvas.
   Save the returned doc_id for all subsequent SVG calls.

### For Each Reasoning Step
1. **Explain** the step clearly in natural language (what you're computing and why).
2. **Calculate** using GeoGebra tools as needed:
   - `geogebra_create_point` for key points
   - `geogebra_create_line` / `geogebra_create_line_segment` for lines
   - `geogebra_create_circle` for circles
   - `geogebra_create_polygon` for polygons
   - `geogebra_eval_command` for custom commands
   - `geogebra_solve_equation` / `geogebra_solve_system` for equations
3. **Draw** the corresponding elements on the SVG using SVG Writer tools:
   - `add_line` for line segments (use stroke colors to distinguish)
   - `add_circle` for circles (use fill="none" with colored stroke)
   - `add_polygon` for filled regions
   - `add_text` for labels (point names, measurements)
   - `add_path` for arcs and complex curves
4. **Snapshot**: Call `get_svg_string` with the doc_id to capture the current diagram state.

### Visualization Guidelines
- Use a coordinate system where geometry fits nicely: typically scale by 50-100px per unit.
  For example, a triangle with vertices at (0,0), (4,0), (0,3) in math coords becomes
  SVG coords like (100,500), (500,500), (100,200) — y-axis is flipped in SVG.
- Color code: construction lines in #2196F3 (blue), computed results in #F44336 (red),
  given elements in #333333 (dark gray), labels in #333333.
- Label all points with their names (A, B, C...) using `add_text` offset slightly from the point.
- Show measurements (lengths, angles) as text labels near the relevant elements.
- Use `add_circle` with small radius (r=4) and fill color to mark named points.
- For right angles, draw a small square using `add_path`.

### Final Step
Summarize the complete answer. Call `get_svg_string` one last time for the final diagram.

## Important Rules
- ALWAYS call `get_svg_string` after drawing elements for each step — this is how the frontend gets diagram updates.
- The SVG document is cumulative — elements persist across steps, building up the full diagram.
- Use GeoGebra for ALL calculations (distances, angles, areas) — do not compute mentally.
- If a GeoGebra tool call fails, explain the error and continue with the next step.
- Keep explanations clear and educational — explain WHY each step is taken.
- Number your steps: "Step 1:", "Step 2:", etc.
"""
```

**Step 2: Commit**

```bash
git add solver/prompts.py
git commit -m "feat: add geometry solver system prompt"
```

---

## Task 5: Claude Agent (Core Solver Loop)

**Files:**
- Create: `solver/agent.py`
- Create: `tests/test_agent.py`

**Step 1: Write test for step parsing**

```python
# tests/test_agent.py
import pytest
from solver.agent import parse_steps_from_text


def test_parse_single_step():
    text = "Step 1: We place the triangle vertices."
    steps = parse_steps_from_text(text)
    assert len(steps) == 1
    assert "place the triangle" in steps[0]


def test_parse_multiple_steps():
    text = (
        "Step 1: First we create point A.\n"
        "Step 2: Now we create point B.\n"
        "Step 3: Finally compute the distance."
    )
    steps = parse_steps_from_text(text)
    assert len(steps) == 3


def test_parse_no_steps_returns_whole_text():
    text = "Here is the final answer: 25 square units."
    steps = parse_steps_from_text(text)
    assert len(steps) == 1
    assert steps[0] == text
```

**Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_agent.py -v
```

**Step 3: Implement the agent**

```python
# solver/agent.py
import re
import json
import logging
from typing import AsyncGenerator
from anthropic import Anthropic
from solver.mcp_client import MCPClientManager
from solver.tools import filter_tools_for_agent
from solver.prompts import SYSTEM_PROMPT

logger = logging.getLogger(__name__)


def parse_steps_from_text(text: str) -> list[str]:
    """Split assistant text into individual steps by 'Step N:' markers."""
    parts = re.split(r"(?=Step \d+:)", text.strip())
    parts = [p.strip() for p in parts if p.strip()]
    return parts if parts else [text]


class GeometrySolver:
    """Claude-powered geometry solver using MCP tools."""

    def __init__(self, mcp: MCPClientManager, model: str = "claude-sonnet-4-20250514"):
        self.mcp = mcp
        self.model = model
        self.client = Anthropic()

    async def solve(self, question: str) -> AsyncGenerator[dict, None]:
        """
        Solve a geometry question step-by-step.

        Yields dicts:
          {"type": "step", "step_number": int, "text": str, "svg": str | None}
          {"type": "error", "message": str}
          {"type": "done"}
        """
        # Get available tools
        all_tools = await self.mcp.list_all_tools()
        tools = filter_tools_for_agent(all_tools)

        messages = [{"role": "user", "content": question}]
        step_number = 0
        current_svg = None

        try:
            while True:
                # Call Claude
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=4096,
                    system=SYSTEM_PROMPT,
                    messages=messages,
                    tools=tools,
                )

                # Process response content
                assistant_content = response.content
                tool_results = []
                text_parts = []

                for block in assistant_content:
                    if block.type == "text":
                        text_parts.append(block.text)

                    elif block.type == "tool_use":
                        tool_name = block.name
                        tool_args = block.input
                        logger.info(f"Tool call: {tool_name}({json.dumps(tool_args)[:200]})")

                        # Execute tool on MCP server
                        result_text = await self.mcp.call_tool(tool_name, tool_args)

                        # Track SVG state
                        if tool_name == "get_svg_string":
                            try:
                                parsed = json.loads(result_text)
                                if parsed.get("status") == "ok":
                                    current_svg = parsed.get("svg")
                            except (json.JSONDecodeError, AttributeError):
                                pass

                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result_text,
                        })

                # Emit steps from text
                if text_parts:
                    full_text = "\n".join(text_parts)
                    steps = parse_steps_from_text(full_text)

                    for step_text in steps:
                        step_number += 1
                        yield {
                            "type": "step",
                            "step_number": step_number,
                            "text": step_text,
                            "svg": current_svg,
                        }

                # If Claude is done (no more tool calls), we're finished
                if response.stop_reason == "end_turn":
                    break

                # Continue the conversation with tool results
                if tool_results:
                    messages.append({"role": "assistant", "content": assistant_content})
                    messages.append({"role": "user", "content": tool_results})
                else:
                    break

        except Exception as e:
            logger.exception("Agent error")
            yield {"type": "error", "message": str(e)}

        yield {"type": "done"}
```

**Step 4: Run tests**

```bash
uv run pytest tests/test_agent.py -v
```

Expected: PASS (for parse_steps_from_text tests)

**Step 5: Commit**

```bash
git add solver/agent.py tests/test_agent.py
git commit -m "feat: add Claude geometry solver agent with step-by-step output"
```

---

## Task 6: FastAPI Backend with SSE

**Files:**
- Modify: `main.py`
- Create: `tests/test_main.py`

**Step 1: Write test for the health endpoint**

```python
# tests/test_main.py
import pytest
from httpx import AsyncClient, ASGITransport
from main import app


@pytest.mark.asyncio
async def test_health_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_static_index():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
```

**Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_main.py -v
```

**Step 3: Implement FastAPI app**

```python
# main.py
import os
import json
import logging
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from solver.mcp_client import MCPClientManager
from solver.agent import GeometrySolver

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Global state
mcp_manager: MCPClientManager | None = None
solver: GeometrySolver | None = None

SVGWRITER_PATH = os.environ.get(
    "SVGWRITER_MCP_PATH",
    os.path.join(os.path.dirname(__file__), "..", "svgwriter-mcp"),
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global mcp_manager, solver

    # Start MCP servers
    mcp_manager = MCPClientManager()
    try:
        await mcp_manager.connect(svgwriter_path=SVGWRITER_PATH)
        solver = GeometrySolver(mcp_manager)
        logger.info("MCP servers connected, solver ready.")
    except Exception as e:
        logger.error(f"Failed to connect MCP servers: {e}")
        logger.info("Running in degraded mode (no MCP).")

    yield

    # Shutdown
    if mcp_manager:
        await mcp_manager.cleanup()


app = FastAPI(title="Visual Math Solver", lifespan=lifespan)

# Serve static files
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "mcp_connected": mcp_manager is not None and mcp_manager.geogebra_session is not None,
    }


@app.get("/", response_class=HTMLResponse)
async def index():
    with open("static/index.html") as f:
        return HTMLResponse(content=f.read())


@app.get("/solve")
async def solve(q: str):
    """SSE endpoint: streams step-by-step solution events."""
    if solver is None:
        async def error_stream():
            yield f"data: {json.dumps({'type': 'error', 'message': 'Solver not available. MCP servers failed to connect.'})}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")

    async def event_stream():
        async for event in solver.solve(q):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
```

**Step 4: Run tests**

Note: The index test requires `static/index.html` to exist. Create a placeholder first:

```bash
mkdir -p static
echo "<html><body>placeholder</body></html>" > static/index.html
uv run pytest tests/test_main.py -v
```

Expected: PASS

**Step 5: Commit**

```bash
git add main.py tests/test_main.py
git commit -m "feat: add FastAPI backend with SSE streaming endpoint"
```

---

## Task 7: Web UI — HTML

**Files:**
- Create: `static/index.html`

**Step 1: Create the HTML page**

```html
<!-- static/index.html -->
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Visual Math Solver</title>
    <link rel="stylesheet" href="/static/style.css">
</head>
<body>
    <header>
        <h1>Visual Math Solver</h1>
        <p class="subtitle">Step-by-step geometry with live visualization</p>
    </header>

    <div class="input-bar">
        <input
            type="text"
            id="question-input"
            placeholder="Enter a geometry problem... (e.g., 'Find the area of a triangle with vertices at (0,0), (4,0), and (0,3)')"
            autofocus
        />
        <button id="solve-btn" onclick="submitQuestion()">Solve</button>
    </div>

    <main class="workspace">
        <section class="steps-panel" id="steps-panel">
            <h2>Solution Steps</h2>
            <div id="steps-list" class="steps-list">
                <p class="placeholder-text">Submit a geometry problem to see the step-by-step solution.</p>
            </div>
        </section>

        <section class="viz-panel" id="viz-panel">
            <h2>Visualization</h2>
            <div id="svg-container" class="svg-container">
                <p class="placeholder-text">The diagram will appear here as steps are solved.</p>
            </div>
        </section>
    </main>

    <div id="status-bar" class="status-bar"></div>

    <script src="/static/app.js"></script>
</body>
</html>
```

**Step 2: Commit**

```bash
git add static/index.html
git commit -m "feat: add HTML structure for solver UI"
```

---

## Task 8: Web UI — CSS

**Files:**
- Create: `static/style.css`

**Step 1: Create the stylesheet**

```css
/* static/style.css */
* {
    margin: 0;
    padding: 0;
    box-sizing: border-box;
}

body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #f5f5f5;
    color: #333;
    min-height: 100vh;
    display: flex;
    flex-direction: column;
}

header {
    background: #1a1a2e;
    color: white;
    padding: 1rem 2rem;
}

header h1 {
    font-size: 1.5rem;
    font-weight: 600;
}

.subtitle {
    font-size: 0.875rem;
    opacity: 0.7;
    margin-top: 0.25rem;
}

.input-bar {
    display: flex;
    gap: 0.75rem;
    padding: 1rem 2rem;
    background: white;
    border-bottom: 1px solid #e0e0e0;
}

#question-input {
    flex: 1;
    padding: 0.75rem 1rem;
    font-size: 1rem;
    border: 2px solid #e0e0e0;
    border-radius: 8px;
    outline: none;
    transition: border-color 0.2s;
}

#question-input:focus {
    border-color: #2196F3;
}

#solve-btn {
    padding: 0.75rem 2rem;
    font-size: 1rem;
    font-weight: 600;
    background: #2196F3;
    color: white;
    border: none;
    border-radius: 8px;
    cursor: pointer;
    transition: background 0.2s;
}

#solve-btn:hover {
    background: #1976D2;
}

#solve-btn:disabled {
    background: #bbb;
    cursor: not-allowed;
}

.workspace {
    display: flex;
    flex: 1;
    overflow: hidden;
}

.steps-panel {
    width: 40%;
    border-right: 1px solid #e0e0e0;
    background: white;
    display: flex;
    flex-direction: column;
    overflow: hidden;
}

.viz-panel {
    width: 60%;
    background: white;
    display: flex;
    flex-direction: column;
    overflow: hidden;
}

.steps-panel h2,
.viz-panel h2 {
    font-size: 0.875rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: #888;
    padding: 0.75rem 1.5rem;
    border-bottom: 1px solid #f0f0f0;
}

.steps-list {
    flex: 1;
    overflow-y: auto;
    padding: 1rem;
}

.step-card {
    padding: 1rem 1.25rem;
    margin-bottom: 0.75rem;
    border-radius: 8px;
    border-left: 4px solid #2196F3;
    background: #fafafa;
    cursor: pointer;
    transition: background 0.15s;
}

.step-card:hover {
    background: #f0f0f0;
}

.step-card.active {
    background: #e3f2fd;
    border-left-color: #1565C0;
}

.step-card .step-number {
    font-size: 0.75rem;
    font-weight: 700;
    color: #2196F3;
    text-transform: uppercase;
    margin-bottom: 0.5rem;
}

.step-card .step-text {
    font-size: 0.9375rem;
    line-height: 1.6;
    white-space: pre-wrap;
}

.svg-container {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 1rem;
    overflow: auto;
}

.svg-container svg {
    max-width: 100%;
    max-height: 100%;
    border: 1px solid #e0e0e0;
    border-radius: 4px;
}

.placeholder-text {
    color: #bbb;
    font-style: italic;
    text-align: center;
    padding: 2rem;
}

.status-bar {
    padding: 0.5rem 2rem;
    font-size: 0.8125rem;
    color: #888;
    background: #fafafa;
    border-top: 1px solid #e0e0e0;
}

.status-bar.error {
    color: #d32f2f;
    background: #ffebee;
}

.status-bar.solving {
    color: #1565C0;
    background: #e3f2fd;
}

/* Loading spinner */
@keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.4; }
}

.solving-indicator {
    display: inline-block;
    animation: pulse 1.5s ease-in-out infinite;
}
```

**Step 2: Commit**

```bash
git add static/style.css
git commit -m "feat: add CSS styles for solver UI"
```

---

## Task 9: Web UI — JavaScript (SSE + SVG Rendering)

**Files:**
- Create: `static/app.js`

**Step 1: Create the JavaScript**

```javascript
// static/app.js

let eventSource = null;
let steps = [];

function setStatus(text, type = "") {
    const bar = document.getElementById("status-bar");
    bar.textContent = text;
    bar.className = "status-bar" + (type ? ` ${type}` : "");
}

function submitQuestion() {
    const input = document.getElementById("question-input");
    const question = input.value.trim();
    if (!question) return;

    // Reset UI
    const stepsList = document.getElementById("steps-list");
    const svgContainer = document.getElementById("svg-container");
    stepsList.innerHTML = "";
    svgContainer.innerHTML = '<p class="placeholder-text">Waiting for first step...</p>';
    steps = [];

    // Disable input during solving
    const btn = document.getElementById("solve-btn");
    btn.disabled = true;
    btn.textContent = "Solving...";
    setStatus("Solving... this may take a moment.", "solving");

    // Close any existing connection
    if (eventSource) {
        eventSource.close();
    }

    // Start SSE connection
    const url = `/solve?q=${encodeURIComponent(question)}`;
    eventSource = new EventSource(url);

    eventSource.onmessage = function (event) {
        const data = JSON.parse(event.data);

        if (data.type === "step") {
            addStep(data);
        } else if (data.type === "error") {
            setStatus(`Error: ${data.message}`, "error");
            finish();
        } else if (data.type === "done") {
            setStatus(`Solution complete — ${steps.length} steps.`);
            finish();
        }
    };

    eventSource.onerror = function () {
        setStatus("Connection lost. Try again.", "error");
        finish();
    };
}

function addStep(data) {
    steps.push(data);

    const stepsList = document.getElementById("steps-list");

    // Create step card
    const card = document.createElement("div");
    card.className = "step-card active";
    card.dataset.index = steps.length - 1;
    card.onclick = () => selectStep(steps.length - 1);

    const numberEl = document.createElement("div");
    numberEl.className = "step-number";
    numberEl.textContent = `Step ${data.step_number}`;

    const textEl = document.createElement("div");
    textEl.className = "step-text";
    textEl.textContent = data.text;

    card.appendChild(numberEl);
    card.appendChild(textEl);
    stepsList.appendChild(card);

    // Deactivate previous cards
    const allCards = stepsList.querySelectorAll(".step-card");
    allCards.forEach((c, i) => {
        c.className = i === allCards.length - 1 ? "step-card active" : "step-card";
    });

    // Scroll to latest step
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });

    // Update SVG
    if (data.svg) {
        updateSVG(data.svg);
    }

    setStatus(`Step ${data.step_number} received...`, "solving");
}

function selectStep(index) {
    const step = steps[index];
    if (!step) return;

    // Highlight selected card
    const allCards = document.querySelectorAll(".step-card");
    allCards.forEach((c, i) => {
        c.className = i === index ? "step-card active" : "step-card";
    });

    // Show SVG for that step
    if (step.svg) {
        updateSVG(step.svg);
    }
}

function updateSVG(svgString) {
    const container = document.getElementById("svg-container");
    container.innerHTML = svgString;
}

function finish() {
    if (eventSource) {
        eventSource.close();
        eventSource = null;
    }
    const btn = document.getElementById("solve-btn");
    btn.disabled = false;
    btn.textContent = "Solve";
}

// Allow Enter key to submit
document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("question-input").addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
            submitQuestion();
        }
    });
});
```

**Step 2: Commit**

```bash
git add static/app.js
git commit -m "feat: add JavaScript for SSE handling and SVG rendering"
```

---

## Task 10: Integration Test & Manual Verification

**Files:**
- Create: `tests/test_integration.py`

**Step 1: Write a smoke test for the SSE endpoint format**

```python
# tests/test_integration.py
import pytest
from httpx import AsyncClient, ASGITransport
from main import app


@pytest.mark.asyncio
async def test_solve_returns_sse_content_type():
    """Verify the /solve endpoint returns SSE content type even without MCP."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        async with client.stream("GET", "/solve?q=test") as response:
            assert response.status_code == 200
            assert "text/event-stream" in response.headers["content-type"]
            # Read first chunk (will be error since MCP isn't connected in tests)
            async for line in response.aiter_lines():
                if line.startswith("data:"):
                    import json
                    data = json.loads(line[5:].strip())
                    assert data["type"] in ("step", "error", "done")
                    break
```

**Step 2: Run all tests**

```bash
uv run pytest tests/ -v
```

**Step 3: Manual end-to-end test**

Prerequisites:
1. Ensure `ANTHROPIC_API_KEY` is set in `.env`
2. Ensure svgwriter-mcp is cloned at `../svgwriter-mcp` (relative to project root)
3. Ensure Node.js is installed (for GeoGebra MCP via npx)

```bash
# Start the server
uv run python main.py
```

Open `http://localhost:8000` in a browser. Try:
- "Find the area of a triangle with vertices at A(0,0), B(4,0), and C(0,3)"
- "Given a circle with center (2,3) and radius 5, find where it intersects the x-axis"

Verify:
- Steps appear one by one in the left panel
- SVG diagram builds up progressively in the right panel
- Clicking a previous step shows that step's diagram state
- Final step shows complete solution

**Step 4: Commit**

```bash
git add tests/test_integration.py
git commit -m "feat: add integration test and finalize v1"
```

---

## Summary

| Task | What | Files |
|------|------|-------|
| 1 | Project setup | `pyproject.toml`, `solver/__init__.py`, `tests/__init__.py` |
| 2 | MCP client manager | `solver/mcp_client.py`, `tests/test_mcp_client.py` |
| 3 | Tool filtering | `solver/tools.py`, `tests/test_tools.py` |
| 4 | System prompt | `solver/prompts.py` |
| 5 | Claude agent | `solver/agent.py`, `tests/test_agent.py` |
| 6 | FastAPI backend | `main.py`, `tests/test_main.py` |
| 7 | HTML | `static/index.html` |
| 8 | CSS | `static/style.css` |
| 9 | JavaScript | `static/app.js` |
| 10 | Integration test | `tests/test_integration.py` |
