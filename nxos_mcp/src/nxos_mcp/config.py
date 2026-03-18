"""
Configuration management for the NX-OS MCP Server.

Loads settings from (in order of precedence):
  1. Environment variables  (highest priority)
  2. config/settings.yaml
  3. Built-in defaults
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from nxos_mcp.exceptions import ConfigurationError


# ---------------------------------------------------------------------------
# Sub-models
# ---------------------------------------------------------------------------


class DeviceConfig(BaseModel):
    """Configuration for a single NX-OS device."""

    id: str = Field(..., description="Unique device identifier")
    hostname: str = Field(..., description="IP address or FQDN")
    username: str = Field(..., description="Login username")
    password: str = Field(..., description="Login password")
    transport: Literal["nxapi", "ssh", "pyats"] = Field("nxapi")
    port: int = Field(443, description="TCP port (443 for NX-API HTTPS, 22 for SSH)")
    ssl_verify: bool = Field(False, description="Verify SSL certificate")
    tags: list[str] = Field(default_factory=list)

    @field_validator("hostname")
    @classmethod
    def hostname_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("hostname cannot be empty")
        return v.strip()


class ConnectionPoolConfig(BaseModel):
    max_connections_per_device: int = 5
    keepalive_interval_seconds: int = 60
    connection_timeout_seconds: int = 10
    retry_attempts: int = 3
    retry_backoff_factor: int = 2


class FeaturesConfig(BaseModel):
    enable_pyats: bool = False
    enable_config_push: bool = False
    enable_audit_log: bool = True
    cache_ttl_seconds: int = 30


class ServerMeta(BaseModel):
    name: str = "nxos-mcp-server"
    version: str = "1.0.0"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "console"] = "console"
    max_concurrent_requests: int = 20
    request_timeout_seconds: int = 30


# ---------------------------------------------------------------------------
# Main settings class (pydantic-settings handles env var injection)
# ---------------------------------------------------------------------------


class Settings(BaseSettings):
    """Top-level settings resolved from env vars + YAML config."""

    model_config = SettingsConfigDict(
        env_prefix="NXOS_MCP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    config_file: str = Field(
        default="config/settings.yaml",
        alias="NXOS_MCP_CONFIG_FILE",
    )

    # Populated after loading YAML
    server: ServerMeta = Field(default_factory=ServerMeta)
    devices: list[DeviceConfig] = Field(default_factory=list)
    connection_pool: ConnectionPoolConfig = Field(default_factory=ConnectionPoolConfig)
    features: FeaturesConfig = Field(default_factory=FeaturesConfig)

    # Quick-start single device from env vars (optional)
    device_id: str | None = Field(None, alias="NXOS_DEVICE_ID")
    device_host: str | None = Field(None, alias="NXOS_DEVICE_HOST")
    device_transport: str | None = Field(None, alias="NXOS_DEVICE_TRANSPORT")
    username: str | None = Field(None, alias="NXOS_USERNAME")
    password: str | None = Field(None, alias="NXOS_PASSWORD")

    audit_log_file: str = Field(
        default="logs/audit.log", alias="NXOS_AUDIT_LOG_FILE"
    )


def _resolve_env(value: Any) -> Any:
    """Recursively resolve ${ENV_VAR} placeholders in YAML values."""
    if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
        env_key = value[2:-1]
        return os.environ.get(env_key, value)
    if isinstance(value, dict):
        return {k: _resolve_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve_env(item) for item in value]
    return value


def load_settings(config_file: str | None = None) -> Settings:
    """
    Load and validate settings, merging YAML file with environment variables.

    Args:
        config_file: Path to the YAML config file. If None, uses the value
                     of the NXOS_MCP_CONFIG_FILE env var or the default.

    Returns:
        Fully validated Settings instance.

    Raises:
        ConfigurationError: If the config file is invalid.
    """
    # Start with env-var / default resolution
    settings = Settings()

    yaml_path = Path(config_file or settings.config_file)

    if yaml_path.exists():
        try:
            with yaml_path.open() as fh:
                raw = yaml.safe_load(fh) or {}
            raw = _resolve_env(raw)
        except yaml.YAMLError as exc:
            raise ConfigurationError(f"Invalid YAML in {yaml_path}: {exc}") from exc

        # Merge YAML into settings
        if "server" in raw:
            settings.server = ServerMeta(**raw["server"])
        if "devices" in raw:
            settings.devices = [DeviceConfig(**d) for d in raw["devices"]]
        if "connection_pool" in raw:
            settings.connection_pool = ConnectionPoolConfig(**raw["connection_pool"])
        if "features" in raw:
            settings.features = FeaturesConfig(**raw["features"])

    # Inject quick-start single device from env vars if no devices loaded yet
    if not settings.devices and settings.device_host and settings.device_id:
        settings.devices.append(
            DeviceConfig(
                id=settings.device_id,
                hostname=settings.device_host,
                username=settings.username or "admin",
                password=settings.password or "",
                transport=settings.device_transport or "nxapi",  # type: ignore[arg-type]
            )
        )

    return settings


# Module-level singleton (lazy init)
_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = load_settings()
    return _settings
