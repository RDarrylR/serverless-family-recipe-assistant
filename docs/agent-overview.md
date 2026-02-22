# Recipe Agent  - How It Works

## Overview

The recipe agent is a conversational AI assistant deployed on **Amazon Bedrock AgentCore**. It helps users search, explore, and analyze recipes from a personal collection stored in a Bedrock Knowledge Base.

The agent is built with the **Strands SDK** and runs as an HTTP service that streams responses back to a React frontend via Server-Sent Events (SSE).

![Agent Request Flow](../diagrams/agent-request-flow.png)

## Request Lifecycle

1. **Authentication**  - The browser sends a JWT token (from Cognito) as a Bearer header to the CloudFront `/chat` endpoint. A CloudFront Function copies the `Authorization` header to `X-Forwarded-Authorization` before CloudFront OAC replaces it with SigV4. The Lambda Function URL handler decodes the JWT from `X-Forwarded-Authorization` to extract the user identity (`sub` claim), then signs the request to AgentCore with SigV4 (IAM auth).

2. **Prompt received**  - The user's message arrives as an HTTP POST to CloudFront `/chat`, which routes to the Lambda Function URL. The Lambda relays the prompt to AgentCore via a SigV4-signed request.

3. **Memory loaded**  - AgentCore's short-term memory (STM) loads prior conversation turns for the current session. Sessions are identified by `{cognito_sub}_{conversation_id}`. Memory events expire after 30 days.

4. **Agent invoked**  - The Strands agent receives the system prompt, memory context, and user message. It decides whether to respond directly or call a tool.

5. **Tool execution**  - The LLM may call one or both tools:
   - **search_recipes**  - Queries the Bedrock Knowledge Base
   - **calculate_nutrition**  - Looks up ingredients via the USDA FoodData Central API

6. **Streaming response**  - The agent streams events back through AgentCore as SSE:
   - `{"tool_use": "search_recipes"}`  - emitted when a tool is invoked (frontend shows "Searching recipes..." indicator)
   - `{"chunk": "..."}`  - text deltas rendered incrementally as markdown

7. **Memory saved**  - After the response completes, the conversation turn is persisted to AgentCore memory for future context.

## Components

### Agent Entrypoint (`agent.py`)

- Registered with `@app.entrypoint` on a `BedrockAgentCoreApp` instance
- Creates a `BedrockModel` with streaming enabled and `max_tokens=8192`
- Wraps each request in an `AgentCoreMemorySessionManager` context
- Instantiates a Strands `Agent` per request with the system prompt and tools
- Implements retry logic (up to 2 retries with 1-second backoff)
- Yields `{"chunk": text}` dicts for SSE text streaming and `{"tool_use": name}` dicts when tools are invoked (deduplicated per tool call)

### LLM Configuration (`config.py`)

| Name | Model ID | Use Case |
|------|----------|----------|
| `nova` (default) | `us.amazon.nova-pro-v1:0` | General use, AWS credits |
| `nova-lite` | `us.amazon.nova-lite-v1:0` | Faster, cheaper |
| `claude` | `us.anthropic.claude-sonnet-4-20250514-v1:0` | Higher quality |
| `claude-haiku` | `us.anthropic.claude-3-5-haiku-20241022-v1:0` | Fast and cheap |

Selected via the `ACTIVE_LLM` environment variable at deploy time.

### System Prompt (`prompts.py`)

The system prompt defines the agent's personality and behavior:

- **Search-first**: Always call `search_recipes` before answering recipe questions. Never make up recipes.
- **Source labeling**: KB results labeled "From your recipe collection"; general knowledge labeled clearly as such.
- **Default list size**: Show top 3 recipes when listing multiple results.
- **Full presentation**: Include name, description, ingredients with quantities, numbered instructions, and nutrition per serving.
- **Nutrition emphasis**: Highlight calories, net carbs, fat, protein, and fiber.
- **USDA integration**: Offer to calculate accurate nutrition when recipes have estimated or missing values.
- **Dietary context**: Keto < 20g net carbs/day, low-carb < 50g net carbs/day.

### Tool: `search_recipes` (`tools/recipe_search.py`)

Searches the Bedrock Knowledge Base using vector similarity.

- **API**: `bedrock-agent-runtime.retrieve()` with `vectorSearchConfiguration`
- **Results**: Top 3 matches (configurable via `numberOfResults`)
- **Score threshold**: Discards results with score < 0.3
- **Chunk merging**: Groups multiple chunks from the same source file back into a single recipe. This prevents recipes split across embedding chunks from appearing incomplete.
- **Output format**: `--- Recipe: {name} (score: {score}) ---\n{full text}`

### Tool: `calculate_nutrition` (`tools/nutrition_lookup.py`)

Calculates per-ingredient and per-serving nutrition using the USDA FoodData Central API.

- **Input**: Newline-separated ingredient list with quantities (e.g., "2 cups almond flour")
- **Process**: Parse quantities/units, look up each ingredient in USDA database, calculate macros
- **Caching**: In-memory LRU cache for USDA lookups within a session
- **Output**: Markdown table with per-ingredient breakdown and totals
- **Macros**: Calories, net carbs, total carbs, fat, protein, fiber
- **Requires**: `USDA_API_KEY` environment variable

## Streaming & Abort Handling

### Normal Flow
The frontend POSTs to CloudFront `/chat`, which routes through CloudFront -> Lambda -> AgentCore. The Lambda streams the AgentCore response back through the Lambda Function URL, through CloudFront, to the browser. The frontend uses `fetch` with `ReadableStream` to consume SSE events. Each `data:` line contains a JSON payload:
- `{"tool_use": "search_recipes"}`  - triggers a labeled indicator ("Searching recipes...", "Calculating nutrition...")
- `{"chunk": "..."}`  - text delta, clears the tool indicator, rendered incrementally as markdown

The frontend strips `<thinking>` blocks before display.

### Abort Flow
When the user clicks the stop button:

1. **Client**: `AbortController.abort()` closes the HTTP connection
2. **Server**: The async generator stalls at `yield` (no consumer). The current in-flight Bedrock inference call completes but no further LLM calls are made.
3. **Client**: Session ID is reset (via `generateUUID()` helper  - uses `crypto.randomUUID()` in secure contexts, falls back to `crypto.getRandomValues()` on HTTP) to prevent the next request from loading corrupted partial context from AgentCore memory.
4. **Trade-off**: Canceling loses server-side conversation history (the agent won't remember earlier turns), but prevents garbled responses from memory contamination.

### New Conversation
When the user clicks "New Chat":
1. Any active stream is aborted
2. Messages are cleared from the UI
3. A new conversation UUID is generated and stored in `sessionStorage`
4. The next request uses the new `{sub}_{conversationId}` as `session_id` in the request body sent through CloudFront -> Lambda -> AgentCore
5. The agent reads `session_id` from the body first (`event.get("session_id")`), falling back to `context.session_id`, then `user_id`  - this ensures reliable session isolation even if the AgentCore runtime doesn't propagate the header

## Deployment

The agent is deployed via `make deploy-agent`, which uses the AgentCore CLI with the configuration in `.bedrock_agentcore.yaml`:

- **Runtime**: Python 3.13, ARM64, Docker container
- **Network**: PUBLIC mode, HTTP protocol
- **Auth**: IAM (Lambda signs with SigV4; no JWT authorizer on AgentCore)
- **Proxy layer**: CloudFront + Lambda Function URL + WAF sit in front of AgentCore, handling JWT validation, SSE streaming, and request protection
- **Memory**: STM-only, 30-day event expiry
- **Observability**: OTLP telemetry enabled (AgentCore provides the endpoint)

## Architecture Diagram

![Current Architecture](../diagrams/current-architecture.png)
