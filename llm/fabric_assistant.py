"""
Fabric AI Assistant – LLM-powered network automation helper.

Capabilities:
  1. config_review   – Review a generated config for best practices / issues
  2. troubleshoot    – Analyse validation failures and suggest fixes
  3. generate_vlan   – Generate new VLAN/VNI/VRF JSON from natural language
  4. explain_config  – Explain a config section in plain English
  5. ask             – Free-form Q&A about the fabric

All functions call OpenWebUI (local LLM) and return structured text.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from llm.openwebui import chat, stream_chat

console = Console()

SYSTEM_PROMPT = """You are a senior network automation engineer specializing in:
- Cisco NXOS VXLAN EVPN fabrics (Spine/Leaf/Border-Leaf/BGW topology)
- Nornir automation framework with Scrapli
- pyATS/Genie validation
- BGP EVPN (RFC 7432), VXLAN (RFC 7348)
- OSPF underlay with unnumbered interfaces
- VPC (Virtual Port-Channel) on NXOS
- DCI (Data Center Interconnect) with EVPN Multi-Site

Be concise, technical, and accurate. Provide NXOS CLI examples when relevant.
Format your responses in Markdown.
"""


def review_config(config_text: str, hostname: str = "") -> str:
    """
    Review a generated NXOS configuration for issues and best practices.

    Returns markdown-formatted review with:
    - Critical issues (breaking changes)
    - Warnings (non-optimal but functional)
    - Suggestions (best practices)
    """
    prompt = f"""Review this NXOS VXLAN EVPN configuration{f' for {hostname}' if hostname else ''}.

Identify:
1. **Critical Issues** – Misconfigurations that will break the fabric
2. **Warnings** – Sub-optimal settings
3. **Best Practice Suggestions** – Improvements

Configuration:
```
{config_text[:6000]}
```
"""
    response = chat(prompt, system=SYSTEM_PROMPT)
    return response


def troubleshoot_failures(
    validation_results: list[dict[str, Any]],
    fabric_state: dict[str, Any] | None = None,
) -> str:
    """
    Analyse pyATS/Nornir validation failures and suggest root causes + fixes.

    Args:
        validation_results: List of ValidationResult dicts from validate_tasks
        fabric_state:       Optional dict with show command outputs
    """
    failed = [r for r in validation_results if not r.get("passed")]
    if not failed:
        return "No failures to analyse."

    failures_text = json.dumps(failed, indent=2)
    state_text = json.dumps(fabric_state, indent=2)[:3000] if fabric_state else ""

    prompt = f"""Analyse these VXLAN EVPN fabric validation failures and provide:
1. **Root Cause Analysis** for each failure
2. **Remediation Steps** (specific NXOS CLI commands)
3. **Prevention** – how to avoid this in future

Failures:
```json
{failures_text}
```
{f'Current fabric state:{chr(10)}```json{chr(10)}{state_text}{chr(10)}```' if state_text else ''}
"""
    response = chat(prompt, system=SYSTEM_PROMPT, temperature=0.1)
    return response


def generate_vlan_json(description: str) -> dict[str, Any] | None:
    """
    Generate a new VLAN/VNI/VRF JSON object from a natural language description.

    Example:
        description = "Add a VLAN for the finance team, production VRF,
                       around VNI 10400"

    Returns a dict ready to append to data/vlans.json.
    """
    prompt = f"""Generate a JSON object for a new VLAN entry in a VXLAN EVPN fabric.

The JSON must follow EXACTLY this schema:
{{
  "id": <vlan_id>,
  "name": "<NAME>",
  "vrf": "<VRF_NAME>",
  "l2_vni": <l2_vni>,
  "svi_ip": "<gateway_ip>",
  "svi_prefix": <prefix_len>,
  "mcast_group": "0.0.0.0",
  "description": "<description>"
}}

Rules:
- l2_vni = 10000 + vlan_id
- svi_ip must be the first usable host in a /24 (x.x.x.1)
- Use a sensible IP range that doesn't conflict with existing ones

Request: {description}

Return ONLY valid JSON, no markdown fences, no explanation.
"""
    response = chat(prompt, system=SYSTEM_PROMPT, temperature=0.0)
    try:
        # Strip any accidental markdown fences
        clean = response.strip().strip("```json").strip("```").strip()
        return json.loads(clean)
    except json.JSONDecodeError:
        console.print(f"[red]LLM returned invalid JSON:[/red] {response}")
        return None


def explain_config_section(config_section: str, context: str = "") -> str:
    """
    Explain a NXOS config section in plain English for documentation/review.
    """
    prompt = f"""Explain this NXOS configuration section in plain English.
Include:
- What it does and why
- How it fits into the VXLAN EVPN fabric design
- Any important parameters or defaults

{f'Context: {context}' if context else ''}

Config:
```
{config_section}
```
"""
    return chat(prompt, system=SYSTEM_PROMPT)


def ask_fabric_question(question: str, stream: bool = False) -> str | None:
    """
    Free-form Q&A about the fabric design, NXOS, or VXLAN EVPN.

    If stream=True, prints directly to stdout and returns None.
    """
    if stream:
        stream_chat(question, system=SYSTEM_PROMPT)
        return None
    return chat(question, system=SYSTEM_PROMPT)


def interactive_session() -> None:
    """
    Launch an interactive chat session with the fabric assistant.
    Type 'exit' or 'quit' to leave.
    """
    console.print(Panel(
        "[bold cyan]Fabric AI Assistant[/bold cyan]\n"
        "Powered by OpenWebUI (local LLM)\n"
        "Ask anything about VXLAN EVPN, NXOS, BGP, VPC...\n"
        "Type [bold]exit[/bold] to quit",
        border_style="cyan",
    ))

    history: list[dict] = []
    while True:
        try:
            user_input = console.input("[bold green]You>[/bold green] ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if user_input.lower() in ("exit", "quit", "q"):
            break
        if not user_input:
            continue

        history.append({"role": "user", "content": user_input})

        response = ask_fabric_question(user_input, stream=False)
        if response:
            console.print(Markdown(response))
            console.print()
            history.append({"role": "assistant", "content": response})
