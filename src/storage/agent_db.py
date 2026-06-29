import os

AGENT_DB_FILENAME = "agent.db"


def resolve_agent_db_path(db_dir: str) -> str:
    """Return the unified agent SQLite file path under the given directory."""
    return os.path.join(db_dir, AGENT_DB_FILENAME)
