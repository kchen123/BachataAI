"""Migration safety: new feature migrations are idempotent and are not applied on boot
until a release is approved (the local dev config points at the production database)."""

import re
from pathlib import Path

from core.app import APPROVED_MIGRATIONS_THROUGH, migrations_to_run

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


def test_new_feature_migrations_are_held_back_by_default(monkeypatch):
    monkeypatch.delenv("PASO_APPLY_MIGRATIONS_THROUGH", raising=False)
    run, held = migrations_to_run(MIGRATIONS)
    assert APPROVED_MIGRATIONS_THROUGH == 21
    assert all(int(f.name[:3]) <= 21 for f in run)
    assert {f.name[:3] for f in held} >= {"022", "023", "024", "025", "026", "027", "028", "029"}


def test_explicit_approval_runs_them(monkeypatch):
    monkeypatch.setenv("PASO_APPLY_MIGRATIONS_THROUGH", "29")
    run, held = migrations_to_run(MIGRATIONS)
    assert any(f.name.startswith("029") for f in run)
    assert not [f for f in held if int(f.name[:3]) <= 29]


def test_existing_migrations_still_run_in_order(monkeypatch):
    monkeypatch.delenv("PASO_APPLY_MIGRATIONS_THROUGH", raising=False)
    run, _ = migrations_to_run(MIGRATIONS)
    names = [f.name for f in run]
    assert names == sorted(names) and names[0].startswith("001") and names[-1].startswith("021")


def test_feature_migrations_are_idempotent():
    for f in sorted(MIGRATIONS.glob("*.sql")):
        if int(f.name[:3]) < 22:
            continue
        sql = f.read_text(encoding="utf-8")
        for stmt in re.findall(r"CREATE\s+(?:UNIQUE\s+)?(?:TABLE|INDEX)\s+(\S+\s+\S+\s+\S+)", sql, re.I):
            assert stmt.upper().startswith("IF NOT EXISTS"), (f.name, stmt)
        assert "DROP " not in sql.upper(), f.name
        assert "password" not in sql.lower(), f.name


def test_feature_tables_have_updated_at():
    # Repository.update() always sets updated_at.
    for f in sorted(MIGRATIONS.glob("*.sql")):
        if int(f.name[:3]) < 22:
            continue
        for body in re.findall(r"CREATE TABLE IF NOT EXISTS \S+ \((.*?)\n\);", f.read_text(encoding="utf-8"), re.S):
            assert "updated_at" in body, f.name
