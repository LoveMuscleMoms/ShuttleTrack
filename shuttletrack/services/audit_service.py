"""AuditService – records administrator changes (NFR-SE-7) and usage events
for statistics (FR-12.1). A failure here is logged but never breaks the
user's request, because these records are secondary to the main action."""
import logging

from ..models import UsageEvent

log = logging.getLogger(__name__)


class AuditService:
    def __init__(self, audit_repo, usage_repo, clock):
        self.audit_repo = audit_repo
        self.usage_repo = usage_repo
        self.clock = clock

    def log(self, user, action, entity_type, entity_id=None, details=None):
        try:
            self.audit_repo.record(user.id if user else None, action, entity_type, entity_id, details, self.clock.now())
        except Exception as exc:  # noqa: BLE001
            log.error("audit log failed: %s", exc)

    def usage(self, user, event_type, **extra):
        try:
            self.usage_repo.record(UsageEvent(user.id if user else None, event_type, self.clock.now(), **extra))
        except Exception as exc:  # noqa: BLE001
            log.error("usage event failed: %s", exc)
