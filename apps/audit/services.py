"""The single entry point for writing audit records."""
import json

from .models import AuditLog

# Any metadata key containing one of these fragments is dropped before storing.
_SENSITIVE_FRAGMENTS = (
    "password", "token", "secret", "authorization", "csrf", "session",
    "email", "phone", "card", "otp",
)


def _sanitize(value):
    if isinstance(value, dict):
        return {
            key: _sanitize(item)
            for key, item in value.items()
            if not any(fragment in str(key).lower() for fragment in _SENSITIVE_FRAGMENTS)
        }
    if isinstance(value, (list, tuple, set)):
        return [_sanitize(item) for item in value]
    return value


def _client_ip(request):
    # REMOTE_ADDR only: X-Forwarded-For is client-controlled unless a trusted proxy is configured.
    return request.META.get("REMOTE_ADDR") if request is not None else None


def record(action, *, actor=None, church=None, target=None, metadata=None, request=None):
    """Create an audit record. Metadata is stripped of sensitive keys and made JSON-safe."""
    if actor is not None and not getattr(actor, "pk", None):
        actor = None
    clean = _sanitize(metadata or {})
    clean = json.loads(json.dumps(clean, default=str))
    return AuditLog.objects.create(
        action=action,
        actor=actor,
        actor_username=actor.get_username() if actor else "",
        church=church,
        target_type=target._meta.label_lower if target is not None else "",
        target_id=str(target.pk) if target is not None else "",
        metadata=clean,
        ip_address=_client_ip(request),
    )
