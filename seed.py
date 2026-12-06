"""Load demo data matching the wireframes into an EMPTY database: `python seed.py`."""
from server.config import Config
from server.db import connect, init_schema
from server.seed_data import seed


def main() -> None:
    conn = connect(Config.from_env().database_path)
    try:
        init_schema(conn)
        print("Demo data loaded." if seed(conn) else "Database is not empty; nothing seeded.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
