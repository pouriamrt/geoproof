import asyncio
import os
import json
import logging
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from mcp import StdioServerParameters
from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
from solver.tools import solver_tool_filter
from solver.agent import GeometrySolver

load_dotenv(override=True)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Global state
solver: GeometrySolver | None = None
_toolsets: list[McpToolset] = []
_solve_lock = asyncio.Lock()

MODEL_NAME = os.environ.get("MODEL_NAME", "openai/gpt-5.2")

# Rate limiting: bypass when APP_ENV=dev
APP_ENV = os.environ.get("APP_ENV", "").lower()
MAX_SOLVES = 5
_solve_count = 0


@asynccontextmanager
async def lifespan(app: FastAPI):
    global solver, _toolsets

    try:
        geogebra_toolset = McpToolset(
            connection_params=StdioConnectionParams(
                server_params=StdioServerParameters(
                    command="npx",
                    args=["@gebrai/gebrai"],
                ),
                timeout=30,
            ),
            tool_filter=solver_tool_filter,
        )

        _toolsets = [geogebra_toolset]

        # Verify MCP tools are discoverable at startup (read-only check)
        try:
            discovered = await geogebra_toolset.get_tools(readonly_context=None)
            names = [t.name for t in discovered]
            logger.info("GeoGebra toolset: discovered %d tools: %s", len(names), names)
        except Exception as e:
            logger.error("GeoGebra toolset: failed to discover tools: %s", e)

        solver = GeometrySolver(
            geogebra_toolset=geogebra_toolset,
            model=MODEL_NAME,
        )
        logger.info("GeoGebra MCP configured, solver ready (model=%s).", MODEL_NAME)
    except Exception as e:
        logger.error(f"Failed to configure MCP toolsets: {e}")
        logger.info("Running in degraded mode (no MCP).")

    yield

    # Shutdown: close MCP connections with timeout to prevent hang on Ctrl+C
    for ts in _toolsets:
        try:
            await asyncio.wait_for(ts.close(), timeout=5.0)
        except asyncio.TimeoutError:
            logger.warning("Toolset close timed out, forcing shutdown.")
        except Exception as e:
            logger.warning(f"Error closing toolset: {e}")
    _toolsets.clear()


app = FastAPI(title="Visual Math Solver", lifespan=lifespan)

# Serve static files
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "solver_available": solver is not None,
        "model": MODEL_NAME,
    }


@app.get("/", response_class=HTMLResponse)
async def index():
    with open(os.path.join(BASE_DIR, "static", "index.html")) as f:
        return HTMLResponse(content=f.read())


@app.get("/remaining")
async def remaining():
    """Return how many solve requests are left (or -1 for unlimited in dev mode)."""
    if APP_ENV == "dev":
        return {"remaining": -1, "limit": -1, "dev": True}
    return {"remaining": max(0, MAX_SOLVES - _solve_count), "limit": MAX_SOLVES, "dev": False}


@app.get("/solve")
async def solve(q: str = Query(..., max_length=2000)):
    """SSE endpoint: streams step-by-step solution events."""
    global _solve_count

    # Rate limit check (skip in dev mode)
    if APP_ENV != "dev" and _solve_count >= MAX_SOLVES:
        async def limit_stream():
            yield f"data: {json.dumps({'type': 'error', 'message': f'Usage limit reached ({MAX_SOLVES} solves). Set APP_ENV=dev to remove the limit.'})}\n\n"
        return StreamingResponse(limit_stream(), media_type="text/event-stream")

    if solver is None:
        async def error_stream():
            yield f"data: {json.dumps({'type': 'error', 'message': 'Solver not available. MCP toolsets failed to configure.'})}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")

    _solve_count += 1

    async def event_stream():
        async with _solve_lock:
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
    import signal
    import uvicorn

    # Force exit on second Ctrl+C if graceful shutdown hangs
    def _force_exit(*_):
        import os
        os._exit(1)

    signal.signal(signal.SIGBREAK, _force_exit)

    uvicorn.run("main:app", host="0.0.0.0", port=8000)
