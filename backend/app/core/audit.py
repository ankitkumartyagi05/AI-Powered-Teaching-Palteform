import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from fastapi import Request

logger = logging.getLogger("security.audit")
if not logger.handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter(
        '{"timestamp": "%(asctime)s", "level": "%(levelname)s", "audit": %(message)s}'
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def log_security_event(
    event_type: str,
    action: str,
    status: str,
    user_id: Optional[str] = None,
    email: Optional[str] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    """Centralized structured security audit event logger."""
    payload = {
        "event_type": event_type,
        "action": action,
        "status": status,
        "user_id": user_id,
        "email": email,
        "ip_address": ip_address,
        "user_agent": user_agent,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "details": details or {},
    }
    logger.info(json.dumps(payload))


def extract_client_ip(request: Request) -> str:
    """Safely extracts client IP considering proxies and direct connections."""
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip.strip()
    if request.client:
        return request.client.host
    return "unknown"

