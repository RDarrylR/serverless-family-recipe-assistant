import asyncio
import logging
import os

from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig
from bedrock_agentcore.memory.integrations.strands.session_manager import AgentCoreMemorySessionManager
from bedrock_agentcore.runtime import BedrockAgentCoreApp
from config import get_model_config
from prompts import SYSTEM_PROMPT
from strands import Agent
from strands.hooks import BeforeToolCallEvent, HookRegistry
from strands.models.bedrock import BedrockModel
from tools.nutrition_lookup import calculate_nutrition
from tools.recipe_search import search_recipes

app = BedrockAgentCoreApp()

# Child of AgentCore's logger  - inherits the RequestContextFormatter handler
# that produces JSON entries routed to CloudWatch.
logger = logging.getLogger("bedrock_agentcore.app.agent")

REGION = os.environ.get("AWS_REGION", "us-east-1")
MEMORY_ID = os.environ.get("MEMORY_ID", "")
MAX_RETRIES = 2
MAX_TOOL_CALLS = 10


class MaxToolCallsHook:
    """Cancel tool execution after MAX_TOOL_CALLS per request to prevent runaway loops."""

    def __init__(self, max_calls=MAX_TOOL_CALLS):
        self.max_calls = max_calls
        self._count = 0

    def register_hooks(self, registry: HookRegistry, **kwargs):
        registry.add_callback(BeforeToolCallEvent, self._on_before_tool_call)

    def _on_before_tool_call(self, event: BeforeToolCallEvent):
        self._count += 1
        if self._count > self.max_calls:
            logger.warning("Tool call limit reached (%d), cancelling", self.max_calls)
            event.cancel_tool = "Maximum tool calls reached. Please provide your best answer with available information."


def create_model():
    """Create and configure the Bedrock model (reused across requests)."""
    model_config = get_model_config()
    return BedrockModel(
        model_id=model_config["model_id"],
        region_name=REGION,
        streaming=True,
        max_tokens=8192,
    )


model = create_model()


@app.entrypoint
async def handle(event, context):
    """Handle incoming requests from AgentCore runtime.

    Expects an event dict with:
        - prompt (str): The user's message
        - user_id (str): Identifier for the user (defaults to "anonymous")

    Yields:
        dicts with "chunk" key containing text deltas for streaming.
    """
    prompt = event.get("prompt", "")

    # Extract session_id from the request body (frontend sends {sub}_{uuid}).
    # AgentCore validates the JWT at the platform level via customJWTAuthorizer
    # but strips the Authorization header before it reaches the handler,
    # so we derive user_id from the session_id prefix instead.
    session_id = event.get("session_id") or context.session_id or "anonymous"
    user_id = session_id.rsplit("_", 1)[0] if "_" in session_id else session_id

    logger.info("request user=%s session=%s", user_id, session_id)

    config = AgentCoreMemoryConfig(
        memory_id=MEMORY_ID,
        session_id=session_id,
        actor_id=user_id,
    )

    for attempt in range(MAX_RETRIES + 1):
        try:
            with AgentCoreMemorySessionManager(config, region_name=REGION) as session_manager:
                agent = Agent(
                    model=model,
                    system_prompt=SYSTEM_PROMPT,
                    tools=[search_recipes, calculate_nutrition],
                    session_manager=session_manager,
                    hooks=[MaxToolCallsHook()],
                    trace_attributes={
                        "session.id": session_id,
                        "user.id": user_id,
                    },
                )
                last_tool = None
                async for stream_event in agent.stream_async(prompt):
                    if "data" in stream_event:
                        yield {"chunk": stream_event["data"]}
                    elif stream_event.get("current_tool_use"):
                        tool_name = stream_event["current_tool_use"].get("name", "")
                        if tool_name and tool_name != last_tool:
                            last_tool = tool_name
                            yield {"tool_use": tool_name}
                return
        except Exception as e:
            logger.warning(f"Attempt {attempt + 1} failed: {e}")
            if attempt == MAX_RETRIES:
                raise
            await asyncio.sleep(1)


if __name__ == "__main__":
    app.run()
