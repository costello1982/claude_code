"""
Claude API + NX-OS MCP Integration Example
===========================================

This example uses the Anthropic Python SDK to connect Claude directly
to the NX-OS MCP server via tool use (no Claude Desktop required).

Useful for:
  - Building automated network health dashboards
  - CI/CD pipeline network validation
  - Automated incident response
  - Custom chatbots for network ops teams

Prerequisites:
    pip install anthropic httpx

Set your API key:
    export ANTHROPIC_API_KEY=sk-ant-...

Usage:
    python examples/claude_api_integration.py
    python examples/claude_api_integration.py --question "Show me all VNI mismatches"
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from typing import Any

try:
    import anthropic
except ImportError:
    print("anthropic not found. Run: pip install anthropic")
    sys.exit(1)

# Reuse the MCPClient from the Ollama example
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from ollama_integration import MCPClient  # noqa: E402


MCP_SERVER_CMD = ["nxos-mcp", "--config", "config/settings.yaml"]

SYSTEM_PROMPT = """
You are an expert Cisco NX-OS network engineer with deep knowledge of
VXLAN-EVPN fabrics. You have access to tools that query live NX-OS devices.

When analyzing network state:
1. Start with list_devices to know what's available
2. Run health_check to establish baseline reachability
3. Use targeted tools for specific diagnostics
4. Provide clear, actionable findings with root cause analysis
5. Suggest remediation steps when issues are found

Always structure your response as:
  ## Summary
  ## Findings
  ## Recommendations
"""


def mcp_tools_to_anthropic(tools: list[dict]) -> list[dict]:
    """Convert MCP tool definitions to Anthropic Claude tool format."""
    return [
        {
            "name": t["name"],
            "description": t["description"],
            "input_schema": t["inputSchema"],
        }
        for t in tools
    ]


async def run_agent(
    question: str,
    model: str = "claude-opus-4-6",
    mcp_cmd: list[str] = MCP_SERVER_CMD,
    max_iterations: int = 15,
) -> str:
    """
    Run an agentic loop with Claude + NX-OS MCP tools.

    Claude autonomously selects and calls tools, reasons over results,
    and produces a final answer.
    """
    mcp = MCPClient(mcp_cmd)
    mcp.start()

    try:
        tools = mcp.list_tools()
        print(f"Loaded {len(tools)} NX-OS tools")

        claude_tools = mcp_tools_to_anthropic(tools)
        client = anthropic.Anthropic()

        messages: list[dict] = [{"role": "user", "content": question}]

        for iteration in range(max_iterations):
            print(f"\nIteration {iteration + 1}/{max_iterations}")

            response = client.messages.create(
                model=model,
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                tools=claude_tools,
                messages=messages,
            )

            # Add assistant response to history
            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "end_turn":
                # Extract final text answer
                for block in response.content:
                    if hasattr(block, "text"):
                        return block.text
                return "Analysis complete."

            elif response.stop_reason == "tool_use":
                # Process all tool calls
                tool_results = []
                for block in response.content:
                    if block.type == "tool_use":
                        tool_name = block.name
                        tool_input = block.input
                        print(f"  → Calling: {tool_name}({list(tool_input.keys())})")

                        try:
                            result = mcp.call_tool(tool_name, tool_input)
                        except Exception as exc:
                            result = json.dumps({"error": str(exc)})

                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result,
                        })

                messages.append({"role": "user", "content": tool_results})

            else:
                break

        return f"Reached iteration limit. Last response: {str(messages[-1])[:500]}"

    finally:
        mcp.stop()


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Claude API + NX-OS MCP")
    parser.add_argument(
        "--question",
        default="Perform a comprehensive VXLAN-EVPN fabric health check across all devices.",
        help="Question to ask Claude",
    )
    parser.add_argument(
        "--model",
        default="claude-opus-4-6",
        help="Claude model to use",
    )
    args = parser.parse_args()

    answer = asyncio.run(run_agent(question=args.question, model=args.model))

    print("\n" + "=" * 70)
    print("CLAUDE ANALYSIS:")
    print("=" * 70)
    print(answer)


if __name__ == "__main__":
    main()
