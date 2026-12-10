"""The alert model shared by all sources."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import hashlib
from typing import Any

from .const import AlertCategory, AlertLevel


@dataclass(frozen=True, slots=True)
class HubAlert:
    """One alert, from any source, ready for display."""

    alert_id: str
    source_id: str
    source_name: str
    level: AlertLevel
    category: AlertCategory
    title: str
    text: str = ""
    icon: str | None = None
    url: str | None = None
    onset: datetime | None = None
    expires: datetime | None = None
    updated: datetime | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        """Hash of what the user sees; an acknowledgement lapses when it changes."""
        content = "\x1f".join((self.level, self.title, self.text))
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    def is_active(self, now: datetime) -> bool:
        """Return True until the alert expires."""
        return self.expires is None or self.expires > now

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly dict (for action responses and diagnostics)."""
        return {
            "alert_id": self.alert_id,
            "source_id": self.source_id,
            "source": self.source_name,
            "level": str(self.level),
            "category": str(self.category),
            "title": self.title,
            "text": self.text,
            "icon": self.icon,
            "url": self.url,
            "onset": self.onset.isoformat() if self.onset else None,
            "expires": self.expires.isoformat() if self.expires else None,
            "updated": self.updated.isoformat() if self.updated else None,
            **({"extra": self.extra} if self.extra else {}),
        }
