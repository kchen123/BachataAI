"""Run once when the server starts: apply approved migrations, bootstrap an admin, starter folders."""
import os
from pathlib import Path

from core.adapters.folders import FoldersAdapter
from core.adapters.repository import Repository
from core.adapters.users import UsersAdapter

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"
STARTER_FOLDERS = ["Musicality", "Isolation", "Footwork", "Sensual", "Basics", "Turns"]

# Highest migration number approved to run automatically on boot. Later migrations are
# skipped until a release approves them: raise this number in that release, or set
# PASO_APPLY_MIGRATIONS_THROUGH for a deliberate, approved run. This protects production,
# because the local dev config also points at Cloud SQL.
APPROVED_MIGRATIONS_THROUGH = 29


def _migration_number(path: Path) -> int | None:
    head = path.name.split("_", 1)[0]
    return int(head) if head.isdigit() else None


def migrations_to_run(migrations_dir: Path = MIGRATIONS,
                      approved_through: int | None = None) -> tuple[list[Path], list[Path]]:
    """(to_run, held_back) in filename order."""
    if approved_through is None:
        env = os.environ.get("PASO_APPLY_MIGRATIONS_THROUGH", "")
        approved_through = int(env) if env.isdigit() else APPROVED_MIGRATIONS_THROUGH
    run, held = [], []
    for f in sorted(migrations_dir.glob("*.sql")):
        n = _migration_number(f)
        (held if n is not None and n > approved_through else run).append(f)
    return run, held


def run_migrations() -> None:
    """Run the approved migrations/*.sql files. They are written to be safe to re-run (IF NOT EXISTS)."""
    to_run, held = migrations_to_run()
    if held:
        print(f"Migrations held back pending release approval: {', '.join(f.name for f in held)}")
    with Repository() as repo:
        for sql_file in to_run:
            try:
                repo.execute(sql_file.read_text(encoding="utf-8"))
            except Exception as e:
                repo.conn.rollback()
                print(f"Migration {sql_file.name}: {e}")
    print("DB migrations complete.")


def seed_admin() -> None:
    """Bootstrap an admin only when explicitly requested, plus starter folders.

    No default credentials: an admin is created only if none exists AND
    PASO_BOOTSTRAP_ADMIN_PASSWORD is set (e.g. for a fresh local database).
    """
    with Repository() as repo:
        users = UsersAdapter(repo)
        user = users.get_by_username("admin")
        if not user:
            bootstrap_pw = os.environ.get("PASO_BOOTSTRAP_ADMIN_PASSWORD")
            if not bootstrap_pw:
                return
            user = users.create("admin", bootstrap_pw, display_name="Admin", role="admin")
            print("Bootstrapped admin user from PASO_BOOTSTRAP_ADMIN_PASSWORD.")
        folders = FoldersAdapter(repo)
        if not folders.list_root(user["id"]):
            for name in STARTER_FOLDERS:
                folders.create(name, user["id"])
            print("Seeded default folders.")
