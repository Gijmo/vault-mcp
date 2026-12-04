# SPDX-FileCopyrightText: 2026 Rob Fischer
# SPDX-License-Identifier: Apache-2.0


"""Heartbeat publisher — emits {live, ready, metrics} to redpanda periodically."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from vault_mcp.health import HealthState, current_health
from vault_mcp.settings import get_settings

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)

DEFAULT_INTERVAL_S = 30.0

_STAR_NAME = "vault-mcp"

BOOT_ID = uuid.uuid4().hex

REVISION_ENV = "STELLAR_REVISION"


def beat(state: HealthState, star: str = _STAR_NAME) -> dict[str, Any]:
    """Return one heartbeat payload for *state*: the ``ops.heartbeat-value`` shape."""
    revision = os.environ.get(REVISION_ENV, "").strip() or None
    return {
        "star": star,
        "live": state.live,
        "ready": state.ready,
        "metrics": dict(state.metrics),
        "ts": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "boot_id": BOOT_ID,
        "revision": revision,
    }


def _kafka_publish(bootstrap: str) -> Callable[[str, dict[str, Any]], None]:
    """Build a ``(topic, payload) -> None`` publish callable backed by Kafka."""
    import confluent_kafka

    producer = confluent_kafka.Producer({"bootstrap.servers": bootstrap})

    def publish(topic: str, payload: dict[str, Any]) -> None:
        producer.produce(topic, json.dumps(payload).encode())
        producer.poll(0)

    return publish


def start_heartbeat(
    interval_s: float = DEFAULT_INTERVAL_S,
) -> threading.Thread | None:
    """Start a daemon thread publishing this star's heartbeat to redpanda."""
    settings = get_settings()
    try:
        publish = _kafka_publish(settings.kafka_bootstrap)
    except ImportError:
        logger.warning(
            "heartbeat: confluent-kafka not installed (the `kafka` extra) — "
            "no heartbeat will be published to %s",
            settings.heartbeat_topic,
        )
        return None

    topic = settings.heartbeat_topic

    def _loop() -> None:
        while True:
            try:
                publish(topic, beat(current_health()))
            except Exception:
                logger.exception("heartbeat: publish failed")
            time.sleep(interval_s)

    thread = threading.Thread(target=_loop, name=f"{_STAR_NAME}-heartbeat", daemon=True)
    thread.start()
    logger.info(
        "heartbeat: publishing to %s every %.0fs",
        settings.heartbeat_topic,
        interval_s,
    )
    return thread
