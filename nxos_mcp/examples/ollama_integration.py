"""
Ollama + NX-OS MCP Integration Example
=======================================

This example shows how to connect a locally-running Ollama model to the
NX-OS MCP server, giving the LLM full tool-call access to your network.

Prerequisites:
  1. Ollama installed and running:  https://ollama.com
  2. A model with function-calling support pulled, e.g.:
       ollama pull llama3.1        (8B / 70B)
       ollama pull qwen2.5:14b    (good tool-calling)
       ollama pull mistral-nemo   (lightweight)
  3. NX-OS MCP server running (see README.md)

Usage:
  python examples/ollama_integration.py
  python examples/ollama_integration.py --model qwen2.5:14b
  python examples/ollama_integration.py --question "Is leaf-01 healthy?"
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Lazy imports — these packages are not required by the MCP server itself
# ---------------------------------------------------------------------------

try:
    import httpx
except ImportError:
    print("httpx not found. Run: pip install httpx")
    sys.exit(1)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_MODEL = "llama3.1"
MCP_SERVER_CMD = ["nxos-mcp", "--config", "config/settings.yaml"]

# System prompt that teaches the LLM what it can do
SYSTEM_PROMPT = """
You are a Cisco NX-OS network engineer assistant.
You have access to a set of tools that query live Cisco NX-OS switches in a
VXLAN-EVPN data centre fabric.

IMPORTANT RULES:
1. Always call list_devices first if you don't know which device IDs exist.
2. Use the most specific tool available rather than running show running-config.
3. When diagnosing an issue, follow this order:
   a. health_check → verify reachability
   b. get_evpn_summary → verify EVPN control plane
   c. get_nve_peers → verify data plane tunnels
   d. specific troubleshooting tools as needed
4. Always cite device_id and command in your analysis.
5. Be concise. Output structured markdown tables when listing many entries.
"""


# ---------------------------------------------------------------------------
# MCP server subprocess management
# ---------------------------------------------------------------------------

class MCPClient:
    """
    Minimal MCP client that speaks JSON-RPC 2.0 over stdio to a subprocess.

    In production, use a proper MCP SDK client. This is intentionally
    minimal for clarity.
    """

    def __init__(self, cmd: list[str]) -> None:
        self._cmd = cmd
        self._proc: subprocess.Popen | None = None
        self._next_id = 1

    def start(self) -> None:
        self._proc = subprocess.Popen(
            self._cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        # Initialize
        self._send_and_recv({"method": "initialize", "params": {}})
        self._send({"method": "initialized", "params": {}})

    def stop(self) -> None:
        if self._proc:
            self._proc.terminate()
            self._proc.wait(timeout=5)

    def _send(self, msg: dict) -> None:
        if "id" not in msg:
            msg["jsonrpc"] = "2.0"
        line = json.dumps(msg) + "\n"
        assert self._proc and self._proc.stdin
        self._proc.stdin.write(line)
        self._proc.stdin.flush()

    def _recv(self) -> dict:
        assert self._proc and self._proc.stdout
        line = self._proc.stdout.readline()
        return json.loads(line)

    def _send_and_recv(self, msg: dict) -> dict:
        msg["jsonrpc"] = "2.0"
        msg["id"] = self._next_id
        self._next_id += 1
        self._send(msg)
        return self._recv()

    def list_tools(self) -> list[dict]:
        resp = self._send_and_recv({"method": "tools/list", "params": {}})
        return resp.get("result", {}).get("tools", [])

    def call_tool(self, name: str, arguments: dict) -> str:
        resp = self._send_and_recv({
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        })
        result = resp.get("result", {})
        content = result.get("content", [{}])
        return content[0].get("text", str(result)) if content else str(result)


# ---------------------------------------------------------------------------
# Ollama chat with tool-calling loop
# ---------------------------------------------------------------------------

async def chat_with_tools(
    question: str,
    model: str = DEFAULT_MODEL,
    mcp_cmd: list[str] = MCP_SERVER_CMD,
    verbose: bool = False,
) -> str:
    """
    Send a question to Ollama and let it call NX-OS MCP tools autonomously.

    Implements a ReAct-style agentic loop:
      1. LLM receives question + available tools
      2. LLM decides which tool to call
      3. Tool result injected back as a user message
      4. Loop continues until LLM provides a final text answer
    """
    print(f"Starting MCP server: {' '.join(mcp_cmd)}")
    mcp = MCPClient(mcp_cmd)
    mcp.start()

    try:
        # Get tool definitions from MCP server
        tools = mcp.list_tools()
        print(f"Loaded {len(tools)} tools from MCP server.")

        # Build Ollama-compatible tool schema
        ollama_tools = [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["inputSchema"],
                },
            }
            for t in tools
        ]

        messages: list[dict] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ]

        async with httpx.AsyncClient(base_url=OLLAMA_BASE_URL, timeout=120) as client:
            # Agentic loop — max 10 tool calls to avoid runaway
            for iteration in range(10):
                payload = {
                    "model": model,
                    "messages": messages,
                    "tools": ollama_tools,
                    "stream": False,
                }
                resp = await client.post("/api/chat", json=payload)
                resp.raise_for_status()
                data = resp.json()

                msg = data.get("message", {})
                messages.append(msg)

                tool_calls = msg.get("tool_calls", [])

                if not tool_calls:
                    # LLM gave a final text answer
                    return msg.get("content", "No answer.")

                # Process each tool call
                for tc in tool_calls:
                    fn = tc.get("function", {})
                    tool_name = fn.get("name", "")
                    arguments = fn.get("arguments", {})

                    if verbose:
                        print(f"\n[Tool Call] {tool_name}({json.dumps(arguments, indent=2)})")

                    tool_result = mcp.call_tool(tool_name, arguments)

                    if verbose:
                        print(f"[Tool Result] {tool_result[:500]}...")

                    # Return tool result to the LLM
                    messages.append({
                        "role": "tool",
                        "content": tool_result,
                    })

            return "Max iterations reached. Partial answer: " + str(messages[-1])

    finally:
        mcp.stop()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Chat with NX-OS via Ollama + MCP")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Ollama model name")
    parser.add_argument(
        "--question",
        default="Give me a full health check of all devices in the inventory.",
        help="Question to ask",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="Show tool calls")
    parser.add_argument(
        "--mcp-cmd",
        default="nxos-mcp",
        help="Command to start the MCP server",
    )
    args = parser.parse_args()

    mcp_cmd = [args.mcp_cmd, "--config", "config/settings.yaml"]

    answer = asyncio.run(
        chat_with_tools(
            question=args.question,
            model=args.model,
            mcp_cmd=mcp_cmd,
            verbose=args.verbose,
        )
    )

    print("\n" + "=" * 60)
    print("ANSWER:")
    print("=" * 60)
    print(answer)


if __name__ == "__main__":
    main()
