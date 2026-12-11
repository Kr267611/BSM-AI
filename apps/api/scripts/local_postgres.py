"""Start a local Postgres 16 with pgvector for development (no install, no Docker).

Uses the `pgserver` package, which ships Postgres binaries. It has wheels for
Python 3.9-3.12 only, so run it with Python 3.12:

    uv run --no-project --python 3.12 --with pgserver scripts/local_postgres.py

It prints a DATABASE_URL; put that in apps/api/.env and start the API.
Data lives in apps/api/data/pg. Press Ctrl+C to stop the database.
"""

import os
import time
from pathlib import Path

import pgserver

DATA = Path(__file__).resolve().parent.parent / "data" / "pg"


def main() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    srv = pgserver.get_server(str(DATA), cleanup_mode="stop")
    srv.psql("CREATE EXTENSION IF NOT EXISTS vector;")
    print("\nLocal Postgres chal raha hai. apps/api/.env mein ye daalo:\n")
    print(f"DATABASE_URL={srv.get_uri()}\n")
    print("Band karne ke liye Ctrl+C.")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        srv.cleanup()
        os._exit(0)


if __name__ == "__main__":
    main()
