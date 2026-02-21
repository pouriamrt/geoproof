import re
import json
import logging
from typing import AsyncGenerator
from anthropic import AsyncAnthropic
from solver.mcp_client import MCPClientManager
from solver.tools import filter_tools_for_agent
from solver.prompts import SYSTEM_PROMPT

logger = logging.getLogger(__name__)

MAX_ITERATIONS = 30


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
        self.client = AsyncAnthropic()

    async def solve(self, question: str) -> AsyncGenerator[dict, None]:
        """
        Solve a geometry question step-by-step.

        Yields dicts:
          {"type": "step", "step_number": int, "text": str, "svg": str | None}
          {"type": "error", "message": str}
          {"type": "done"}
        """
        tools = filter_tools_for_agent(self.mcp.get_cached_tools())

        messages = [{"role": "user", "content": question}]
        step_number = 0
        current_svg = None

        try:
            for _iteration in range(MAX_ITERATIONS):
                response = await self.client.messages.create(
                    model=self.model,
                    max_tokens=4096,
                    system=SYSTEM_PROMPT,
                    messages=messages,
                    tools=tools,
                )

                # Handle truncated responses
                if response.stop_reason == "max_tokens":
                    logger.warning("Claude response truncated (max_tokens).")
                    # Still process any text that was generated
                    for block in response.content:
                        if block.type == "text" and block.text.strip():
                            step_number += 1
                            yield {
                                "type": "step",
                                "step_number": step_number,
                                "text": block.text + "\n\n(Response truncated due to length.)",
                                "svg": current_svg,
                            }
                    break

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

                if response.stop_reason == "end_turn":
                    break

                # Continue the conversation with tool results
                if tool_results:
                    messages.append({
                        "role": "assistant",
                        "content": [block.model_dump() for block in assistant_content],
                    })
                    messages.append({"role": "user", "content": tool_results})
                else:
                    break
            else:
                yield {"type": "error", "message": "Solution exceeded maximum iterations."}

        except Exception as e:
            logger.exception("Agent error")
            yield {"type": "error", "message": str(e)}

        yield {"type": "done"}
