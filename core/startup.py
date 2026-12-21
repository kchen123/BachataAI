"""Run once when the server starts: apply migrations, seed the admin user and starter folders."""
from pathlib import Path

from core.adapters.folders import FoldersAdapter
from core.adapters.repository import Repository
from core.adapters.users import UsersAdapter

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"
STARTER_FOLDERS = ["Musicality", "Isolation", "Footwork", "Sensual", "Basics", "Turns"]


def run_migrations() -> None:
    """Run every migrations/*.sql file. They are written to be safe to re-run (IF NOT EXISTS)."""
    with Repository() as repo:
        for sql_file in sorted(MIGRATIONS.glob("*.sql")):
            try:
                repo.execute(sql_file.read_text(encoding="utf-8"))
            except Exception as e:
                repo.conn.rollback()
                print(f"Migration {sql_file.name}: {e}")
    print("DB migrations complete.")


def seed_admin() -> None:
    with Repository() as repo:
        users = UsersAdapter(repo)
        user = users.get_by_username("admin")
        if not user:
            user = users.create("admin", "admin", display_name="Admin", email="test@gmail.com", role="admin")
            print("Seeded admin user.")
        folders = FoldersAdapter(repo)
        if not folders.list_root(user["id"]):
            for name in STARTER_FOLDERS:
                folders.create(name, user["id"])
            print("Seeded default folders.")
