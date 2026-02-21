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
        self._cached_tools: list[dict] = []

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

        # Build tool→server routing map and cache tool definitions
        await self._build_tool_map()

    async def _build_tool_map(self):
        """Map each tool name to its server and cache tool definitions."""
        self._tool_to_server.clear()
        self._cached_tools.clear()

        if self.geogebra_session:
            result = await self.geogebra_session.list_tools()
            for tool in result.tools:
                self._tool_to_server[tool.name] = "geogebra"
                self._cached_tools.append({
                    "name": tool.name,
                    "description": tool.description or "",
                    "input_schema": tool.inputSchema,
                })

        if self.svgwriter_session:
            result = await self.svgwriter_session.list_tools()
            for tool in result.tools:
                self._tool_to_server[tool.name] = "svgwriter"
                self._cached_tools.append({
                    "name": tool.name,
                    "description": tool.description or "",
                    "input_schema": tool.inputSchema,
                })

    def get_cached_tools(self) -> list[dict]:
        """Return cached tool definitions in Anthropic API format."""
        return self._cached_tools

    async def call_tool(self, tool_name: str, arguments: dict) -> str:
        """Route a tool call to the correct MCP server and return the text result."""
        server = self._tool_to_server.get(tool_name)
        if server is None:
            return f"Error: Unknown tool '{tool_name}'"

        session = (
            self.geogebra_session if server == "geogebra"
            else self.svgwriter_session
        )

        try:
            result = await session.call_tool(tool_name, arguments)
        except Exception as e:
            logger.warning(f"Tool call failed: {tool_name}: {e}")
            return f"Error calling {tool_name}: {e}"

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
