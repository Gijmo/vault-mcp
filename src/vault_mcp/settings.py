# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Typed runtime configuration for vault-mcp."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Process configuration, validated from the environment."""

    model_config = SettingsConfigDict(
        env_prefix="VAULT_MCP_",
        extra="ignore",
    )

    log_level: str = "INFO"
    otel_endpoint: str = "http://hemera-otelcol:4318"
    otel_enabled: bool = True
    kafka_bootstrap: str = "localhost:9092"
    heartbeat_topic: str = "vault-mcp._ops.heartbeat"
    host: str = "127.0.0.1"
    port: int = 8000


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings singleton (constructed once)."""
    return Settings()
