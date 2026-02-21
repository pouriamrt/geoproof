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
            async for line in response.aiter_lines():
                if line.startswith("data:"):
                    import json
                    data = json.loads(line[5:].strip())
                    assert data["type"] in ("step", "error", "done")
                    break


@pytest.mark.asyncio
async def test_solve_rejects_long_query():
    """Verify the /solve endpoint rejects queries over 2000 characters."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        long_query = "a" * 2001
        response = await client.get(f"/solve?q={long_query}")
        assert response.status_code == 422
