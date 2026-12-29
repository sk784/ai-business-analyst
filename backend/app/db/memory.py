"""Explicit ephemeral development repository. No fallback from PostgreSQL."""
import asyncio
from copy import deepcopy
from uuid import uuid4

from app.application.revisions import (
    Dataset, Report, conflict, missing, new_revision,
)


class MemoryRepository:
    mode = "memory_volatile"

    def __init__(self):
        self.lock = asyncio.Lock()
        self.datasets = {}
        self.revisions = {}
        self.operations = {}
        self.reports = {}
        self.report_keys = {}

    async def create_dataset(self, name):
        async with self.lock:
            d = Dataset(uuid4(), name)
            self.datasets[d.id] = d
            return d

    async def list_revisions(self, dataset_id):
        async with self.lock:
            if dataset_id not in self.datasets:
                raise missing()
            return sorted((r for r in self.revisions.values() if r.dataset_id == dataset_id),
                          key=lambda r: r.number)

    async def get_revision(self, revision_id):
        async with self.lock:
            if revision_id not in self.revisions:
                raise missing()
            return self.revisions[revision_id]

    async def import_revision(self, dataset_id, source, force, key):
        async with self.lock:
            if dataset_id not in self.datasets:
                raise missing()
            op_key = (dataset_id, key)
            payload = (source.fingerprint, force)
            if key and op_key in self.operations:
                old_payload, rid = self.operations[op_key]
                if old_payload != payload:
                    raise conflict("Idempotency-Key уже связан с другим импортом")
                return self.revisions[rid], False
            existing = [r for r in self.revisions.values() if r.dataset_id == dataset_id]
            match = next((r for r in sorted(existing, key=lambda r: r.number)
                          if r.source.fingerprint == source.fingerprint), None)
            if not force and match:
                r, created = match, False
            else:
                r = new_revision(dataset_id, max((x.number for x in existing), default=0) + 1, source)
                self.revisions[r.id] = r
                created = True
            if key:
                self.operations[op_key] = (payload, r.id)
            return r, created

    async def change_revision(self, revision_id, change):
        async with self.lock:
            old = self.revisions.get(revision_id)
            if old is None:
                raise missing()
            new = change(old)
            self.revisions[revision_id] = new
            return new

    async def save_report(self, report):
        async with self.lock:
            revision = self.revisions.get(report.revision_id)
            if revision is None:
                raise missing()
            if revision.state != "SEALED":
                raise conflict("Сначала закройте ревизию")
            key = (report.revision_id, report.as_of, report.completeness, report.rule_version)
            old_id = self.report_keys.get(key)
            if old_id:
                return deepcopy(self.reports[old_id]), False
            self.report_keys[key] = report.id
            self.reports[report.id] = deepcopy(report)
            return deepcopy(report), True

    async def get_report(self, report_id):
        async with self.lock:
            if report_id not in self.reports:
                raise missing()
            return deepcopy(self.reports[report_id])

    async def list_reports(self, revision_id):
        async with self.lock:
            if revision_id not in self.revisions:
                raise missing()
            return [deepcopy(r) for r in self.reports.values() if r.revision_id == revision_id]
