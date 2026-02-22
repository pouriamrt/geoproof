import asyncio
import os
import json
import logging
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from solver.mcp_client import MCPClientManager
from solver.agent import GeometrySolver

load_dotenv(override=True)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Global state
mcp_manager: MCPClientManager | None = None
solver: GeometrySolver | None = None
_solve_lock = asyncio.Lock()

SVGWRITER_PATH = os.environ.get(
    "SVGWRITER_MCP_PATH",
    os.path.join(BASE_DIR, "..", "svgwriter-mcp"),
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
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "mcp_connected": mcp_manager is not None and mcp_manager.geogebra_session is not None,
    }


@app.get("/", response_class=HTMLResponse)
async def index():
    with open(os.path.join(BASE_DIR, "static", "index.html")) as f:
        return HTMLResponse(content=f.read())


@app.get("/solve")
async def solve(q: str = Query(..., max_length=2000)):
    """SSE endpoint: streams step-by-step solution events."""
    if solver is None:
        async def error_stream():
            yield f"data: {json.dumps({'type': 'error', 'message': 'Solver not available. MCP servers failed to connect.'})}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")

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
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
