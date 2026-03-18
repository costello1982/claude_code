"""
Structured logging setup for the NX-OS MCP server.

Uses structlog with either JSON (production) or human-readable (development)
output, and an optional rotating audit log for all tool invocations.
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path
from typing import Any

import structlog


def configure_logging(
    log_level: str = "INFO",
    log_format: str = "console",
    audit_log_file: str | None = None,
) -> None:
    """
    Configure structured logging for the entire application.

    Args:
        log_level:       Standard Python log level string.
        log_format:      'json' for machine-readable, 'console' for human.
        audit_log_file:  If set, write a separate JSONL audit trail here.
    """
    level = getattr(logging, log_level.upper(), logging.INFO)

    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
    ]

    if log_format == "json":
        renderer: Any = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=True)

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        processor=renderer,
        foreign_pre_chain=shared_processors,
    )

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(level)

    # Silence noisy third-party loggers
    for noisy in ("httpx", "httpcore", "paramiko", "netmiko"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    # Optional audit log (always JSONL)
    if audit_log_file:
        _setup_audit_log(audit_log_file, shared_processors)


def _setup_audit_log(path: str, pre_chain: list[Any]) -> None:
    """Configure a rotating JSONL audit log file."""
    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    audit_formatter = structlog.stdlib.ProcessorFormatter(
        processor=structlog.processors.JSONRenderer(),
        foreign_pre_chain=pre_chain,
    )

    audit_handler = logging.handlers.RotatingFileHandler(
        log_path,
        maxBytes=50 * 1024 * 1024,  # 50 MB
        backupCount=10,
        encoding="utf-8",
    )
    audit_handler.setFormatter(audit_formatter)

    audit_logger = logging.getLogger("nxos_mcp.audit")
    audit_logger.addHandler(audit_handler)
    audit_logger.setLevel(logging.INFO)
    audit_logger.propagate = False


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a bound structlog logger for a given module name."""
    return structlog.get_logger(name)
