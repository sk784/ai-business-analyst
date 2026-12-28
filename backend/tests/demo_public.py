"""Local CLI: real domain calculation on synthetic inputs and manual test approvals."""
from datetime import date
import json

from app.domain.reconcile import reconcile
from app.domain.serialize import to_jsonable
from tests.fixture_loader import load_snapshot

if __name__ == "__main__":
    result = reconcile(load_snapshot(), date(2026, 12, 28), True)
    print(json.dumps(to_jsonable(result), ensure_ascii=False, indent=2))
