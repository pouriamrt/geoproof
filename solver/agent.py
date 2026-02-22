import re
import json
import logging
from typing import AsyncGenerator

from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import InMemoryRunner
from google.adk.tools.mcp_tool import McpToolset
from google.genai import types

from solver.prompts import SYSTEM_PROMPT

logger = logging.getLogger(__name__)

MAX_ITERATIONS = 30


def parse_steps_from_text(text: str) -> list[str]:
    """Split assistant text into individual steps by 'Step N:' markers."""
    parts = re.split(r"(?=Step \d+:)", text.strip())
    parts = [p.strip() for p in parts if p.strip()]
    return parts if parts else [text]


def _extract_svg_from_response(resp: types.FunctionResponse) -> str | None:
    """Extract SVG string from a get_svg_string function response.

    The ADK wraps MCP responses as:
      resp.response = {'content': [{'type': 'text', 'text': '{"status":"ok","svg":"..."}'}]}
    """
    if not resp.response:
        return None

    content = resp.response.get("content") or resp.response.get("result")
    if not content:
        return None

    for item in content:
        text = item.get("text") if isinstance(item, dict) else getattr(item, "text", None)
        if not text:
            continue
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict) and parsed.get("status") == "ok":
                return parsed.get("svg")
        except (json.JSONDecodeError, TypeError):
            continue

    return None


class GeometrySolver:
    """LLM-powered geometry solver using Google ADK with LiteLLM."""

    def __init__(self, toolsets: list[McpToolset], model: str = "openai/gpt-4o"):
        self.toolsets = toolsets
        self.model = model

    async def solve(self, question: str) -> AsyncGenerator[dict, None]:
        """
        Solve a geometry question step-by-step.

        Yields dicts:
          {"type": "step", "step_number": int, "text": str, "svg": str | None}
          {"type": "error", "message": str}
          {"type": "done"}
        """
        agent = LlmAgent(
            model=LiteLlm(model=self.model),
            name="geometry_solver",
            description="Solves geometry problems step-by-step with diagrams.",
            instruction=SYSTEM_PROMPT,
            tools=list(self.toolsets),
        )

        runner = InMemoryRunner(agent=agent, app_name="visual_math_solver")
        session = await runner.session_service.create_session(
            app_name="visual_math_solver", user_id="user",
        )

        user_message = types.Content(
            role="user",
            parts=[types.Part(text=question)],
        )

        step_number = 0
        current_svg = None

        try:
            async for event in runner.run_async(
                user_id="user",
                session_id=session.id,
                new_message=user_message,
            ):
                # Handle tool call/response events
                fn_calls = event.get_function_calls()
                fn_responses = event.get_function_responses()
                if fn_calls or fn_responses:
                    if fn_calls:
                        logger.info("Tool calls: %s", [c.name for c in fn_calls])
                    if fn_responses:
                        for resp in fn_responses:
                            logger.info("Tool response: %s", resp.name)
                            if resp.name == "get_svg_string":
                                svg = _extract_svg_from_response(resp)
                                if svg:
                                    current_svg = svg
                                    logger.info("SVG captured (%d chars)", len(svg))
                    continue

                # Skip partial streaming chunks
                if event.partial:
                    continue

                # Extract text from the event
                if event.content and event.content.parts:
                    text_parts = []
                    for part in event.content.parts:
                        if part.text and not part.thought:
                            text_parts.append(part.text)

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

        except Exception as e:
            logger.exception("Agent error")
            yield {"type": "error", "message": str(e)}
        finally:
            # Detach toolsets before closing the runner so it doesn't
            # close our shared MCP connections.
            agent.tools = []
            await runner.close()

        yield {"type": "done"}
