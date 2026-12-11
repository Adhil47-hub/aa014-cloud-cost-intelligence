"""In-memory stores for workflows and audit records (MVP only).

Both stores are process-local, thread-safe for simple use, and bounded.
They are created as module-level singletons and injected where used.
"""

from __future__ import annotations

import threading

from app.models.audit import AuditRecord
from app.models.workflow_context import WorkflowContext


class WorkflowStore:
    """Keeps the most recent workflow contexts so the UI can list them."""

    def __init__(self, max_records: int = 100) -> None:
        self._lock = threading.Lock()
        self._records: dict[str, WorkflowContext] = {}
        self._order: list[str] = []
        self._max_records = max_records

    def save(self, context: WorkflowContext) -> WorkflowContext:
        with self._lock:
            if context.workflow_id not in self._records:
                self._order.append(context.workflow_id)
            self._records[context.workflow_id] = context
            while len(self._order) > self._max_records:
                oldest = self._order.pop(0)
                self._records.pop(oldest, None)
        return context

    def get(self, workflow_id: str) -> WorkflowContext | None:
        with self._lock:
            return self._records.get(workflow_id)

    def list(self) -> list[WorkflowContext]:
        with self._lock:
            return [self._records[key] for key in reversed(self._order)]

    def clear(self) -> None:
        with self._lock:
            self._records.clear()
            self._order.clear()


class AuditStore:
    """In-memory audit trail. Append-only during normal operation."""

    def __init__(self, max_records: int = 200) -> None:
        self._lock = threading.Lock()
        self._records: dict[str, AuditRecord] = {}
        self._order: list[str] = []
        self._max_records = max_records

    def add(self, record: AuditRecord) -> AuditRecord:
        with self._lock:
            self._records[record.audit_id] = record
            self._order.append(record.audit_id)
            while len(self._order) > self._max_records:
                oldest = self._order.pop(0)
                self._records.pop(oldest, None)
        return record

    def get(self, audit_id: str) -> AuditRecord | None:
        with self._lock:
            return self._records.get(audit_id)

    def list(self) -> list[AuditRecord]:
        with self._lock:
            return [self._records[key] for key in reversed(self._order)]

    def clear(self) -> None:
        with self._lock:
            self._records.clear()
            self._order.clear()


WORKFLOW_STORE = WorkflowStore()
AUDIT_STORE = AuditStore()
