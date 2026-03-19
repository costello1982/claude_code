"""
OpenWebUI / Ollama client – OpenAI-compatible API.

OpenWebUI exposes an OpenAI-compatible endpoint so we use the
openai SDK pointed at the local OpenWebUI instance.

Configure via environment variables:
  OPENWEBUI_BASE_URL  – e.g. http://localhost:3000/api
  OPENWEBUI_API_KEY   – API key (if auth is enabled)
  OPENWEBUI_MODEL     – model name (e.g. "llama3", "mistral", "codellama")
"""

from __future__ import annotations

import os
from typing import Optional

from openai import OpenAI

OPENWEBUI_BASE_URL = os.getenv("OPENWEBUI_BASE_URL", "http://localhost:3000/api")
OPENWEBUI_API_KEY = os.getenv("OPENWEBUI_API_KEY", "none")
OPENWEBUI_MODEL = os.getenv("OPENWEBUI_MODEL", "llama3")


def get_client() -> OpenAI:
    """Return an OpenAI client pointed at the local OpenWebUI instance."""
    return OpenAI(
        base_url=OPENWEBUI_BASE_URL,
        api_key=OPENWEBUI_API_KEY,
    )


def chat(
    prompt: str,
    system: str = "",
    model: Optional[str] = None,
    temperature: float = 0.2,
    max_tokens: int = 4096,
) -> str:
    """
    Send a chat completion request to OpenWebUI.

    Args:
        prompt:      User message
        system:      System prompt (persona / context)
        model:       Override model (defaults to OPENWEBUI_MODEL env var)
        temperature: Sampling temperature (low = deterministic)
        max_tokens:  Response length limit

    Returns:
        The assistant's reply as a string.
    """
    client = get_client()
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    response = client.chat.completions.create(
        model=model or OPENWEBUI_MODEL,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    return response.choices[0].message.content


def stream_chat(
    prompt: str,
    system: str = "",
    model: Optional[str] = None,
) -> None:
    """Stream a chat response to stdout (for interactive CLI use)."""
    client = get_client()
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    with client.chat.completions.stream(
        model=model or OPENWEBUI_MODEL,
        messages=messages,
        temperature=0.3,
    ) as stream:
        for chunk in stream:
            delta = chunk.choices[0].delta.content or ""
            print(delta, end="", flush=True)
    print()
