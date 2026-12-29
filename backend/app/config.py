"""Runtime settings; never include credentials in responses or logs."""
from dataclasses import dataclass, field
import os


@dataclass(frozen=True, slots=True)
class Settings:
    db_required: bool = False
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_user: str = "analyst"
    postgres_password: str = field(default="", repr=False)
    postgres_db: str = "analyst"
    assistant_engine: str = "reference"
    local_planner: bool = False
    local_embeddings: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        db_required = os.getenv("DB_REQUIRED", "false").strip().lower()
        if db_required not in {"true", "false"}:
            raise ValueError("DB_REQUIRED must be true or false")
        flags = {}
        for name in ("LOCAL_PLANNER", "LOCAL_EMBEDDINGS"):
            value = os.getenv(name, "false").strip().lower()
            if value not in {"true", "false"}:
                raise ValueError(f"{name} must be true or false")
            flags[name.lower()] = value == "true"
        return cls(
            **flags,
            db_required=db_required == "true",
            postgres_host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
            postgres_port=int(os.getenv("POSTGRES_PORT", "5432")),
            postgres_user=os.getenv("POSTGRES_USER", "analyst"),
            postgres_password=os.getenv("POSTGRES_PASSWORD", ""),
            postgres_db=os.getenv("POSTGRES_DB", "analyst"),
            assistant_engine=os.getenv("ASSISTANT_ENGINE", "reference"),
        )
