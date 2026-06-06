"""
ConfigAI MCP Server

Exposes live infrastructure data as tools the LLM can call.
Tools: get_config, query_metrics, list_active_alerts, get_incident_history
"""

import os
import json
import httpx
import logging
from fastapi import FastAPI
from pydantic import BaseModel
from typing import Any, Optional
from anthropic import Anthropic

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

CONFIG_URL  = os.getenv("CONFIG_SERVICE_URL",  "http://config-service:8081")
METRICS_URL = os.getenv("METRICS_SERVICE_URL", "http://metrics-service:8082")
RAG_URL     = os.getenv("RAG_SERVICE_URL",     "http://rag-service:8083")
LLM_MODEL   = os.getenv("LLM_MODEL", "claude-sonnet-4-20250514")

app = FastAPI(title="ConfigAI MCP Server", version="1.0.0")
client = Anthropic(api_key=os.getenv("LLM_API_KEY"))
http = httpx.AsyncClient(timeout=10.0)

# ── MCP Tool definitions ───────────────────────────────────────────────────────

TOOLS = [
    {
        "name": "get_config",
        "description": "Fetch the current configuration for a service in a specific environment.",
        "input_schema": {
            "type": "object",
            "properties": {
                "service": {"type": "string", "description": "Service name, e.g. 'payments-api'"},
                "environment": {
                    "type": "string",
                    "enum": ["dev", "staging", "prod"],
                    "description": "Target environment",
                },
            },
            "required": ["service", "environment"],
        },
    },
    {
        "name": "query_metrics",
        "description": "Get latency percentiles for a service over a time range.",
        "input_schema": {
            "type": "object",
            "properties": {
                "service":     {"type": "string",  "description": "Service name"},
                "metric_name": {"type": "string",  "description": "Metric name, e.g. 'request_latency_ms'"},
                "hours":       {"type": "integer", "description": "How many hours back to query (default 1)"},
                "percentile":  {"type": "number",  "description": "Percentile: 50, 95, or 99"},
            },
            "required": ["service", "metric_name"],
        },
    },
    {
        "name": "list_active_alerts",
        "description": "List all currently firing alerts across all services.",
        "input_schema": {
            "type": "object",
            "properties": {
                "service":  {"type": "string", "description": "Optional: filter by service name"},
                "severity": {"type": "string", "enum": ["info", "warning", "critical"]},
            },
        },
    },
    {
        "name": "get_incident_history",
        "description": "Retrieve recent past incidents, optionally for a specific service.",
        "input_schema": {
            "type": "object",
            "properties": {
                "days":    {"type": "integer", "description": "Look back N days (default 30)"},
                "service": {"type": "string",  "description": "Optional: filter by service name"},
            },
        },
    },
]


# ── Tool execution ─────────────────────────────────────────────────────────────

async def execute_tool(name: str, inputs: dict) -> Any:
    """Call the appropriate downstream service for each tool."""
    if name == "get_config":
        r = await http.get(
            f"{CONFIG_URL}/api/configs",
            params={"service": inputs["service"], "env": inputs["environment"]},
        )
        return r.json()

    elif name == "query_metrics":
        r = await http.get(
            f"{METRICS_URL}/api/metrics/percentiles",
            params={
                "service":     inputs["service"],
                "metric_name": inputs["metric_name"],
                "hours":       inputs.get("hours", 1),
                "percentile":  inputs.get("percentile", 95),
            },
        )
        return r.json()

    elif name == "list_active_alerts":
        params = {}
        if "service"  in inputs: params["service"]  = inputs["service"]
        if "severity" in inputs: params["severity"] = inputs["severity"]
        r = await http.get(f"{METRICS_URL}/api/alerts/active", params=params)
        return r.json()

    elif name == "get_incident_history":
        r = await http.post(
            f"{RAG_URL}/rag/search",
            json={
                "query":          "recent incidents",
                "top_k":          10,
                "service_filter": inputs.get("service"),
            },
        )
        return r.json()

    return {"error": f"Unknown tool: {name}"}


# ── API ────────────────────────────────────────────────────────────────────────

class QueryRequest(BaseModel):
    question: str
    context: Optional[str] = None


class QueryResponse(BaseModel):
    answer: str
    tools_called: list[str]


@app.post("/mcp/query", response_model=QueryResponse)
async def query(req: QueryRequest):
    """
    Main endpoint: takes a natural language question, runs an agentic
    LLM loop that calls MCP tools to retrieve live data, then returns
    a grounded answer.
    """
    system = (
        "You are an infrastructure intelligence assistant for ConfigAI. "
        "You have tools to query live configuration, metrics, alerts, and incident history. "
        "Always use tools to ground your answers in real data. Be concise and precise."
    )
    messages = [{"role": "user", "content": req.question}]
    tools_called = []

    # Agentic loop — keep calling tools until LLM stops requesting them
    for _ in range(5):  # max 5 tool rounds
        response = client.messages.create(
            model=LLM_MODEL,
            max_tokens=1024,
            system=system,
            tools=TOOLS,
            messages=messages,
        )

        if response.stop_reason == "end_turn":
            # Extract final text answer
            answer = next(
                (b.text for b in response.content if hasattr(b, "text")), ""
            )
            return QueryResponse(answer=answer, tools_called=tools_called)

        if response.stop_reason == "tool_use":
            # Execute all requested tool calls
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    tools_called.append(block.name)
                    logger.info(f"Tool call: {block.name}({block.input})")
                    result = await execute_tool(block.name, block.input)
                    tool_results.append({
                        "type":        "tool_result",
                        "tool_use_id": block.id,
                        "content":     json.dumps(result),
                    })

            # Append assistant turn + tool results to message history
            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user",      "content": tool_results})

    return QueryResponse(
        answer="Could not resolve the query within the tool call limit.",
        tools_called=tools_called,
    )


@app.get("/health")
async def health():
    return {"status": "ok", "service": "mcp-server"}
