"""Application configuration loaded from environment variables or a .env file."""

import os
from pathlib import Path
from typing import Dict

from dotenv import load_dotenv


load_dotenv(Path(__file__).resolve().parent / ".env")


def get_db_config(include_database: bool = True) -> Dict[str, object]:
    """Return mysql-connector settings, optionally omitting the target database."""
    config: Dict[str, object] = {
        "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER", "root"),
        "password": os.getenv("MYSQL_PASSWORD", ""),
        "connection_timeout": int(os.getenv("MYSQL_CONNECT_TIMEOUT", "10")),
        "autocommit": False,
    }
    if include_database:
        config["database"] = os.getenv("MYSQL_DATABASE", "thai_lottery")
    return config
