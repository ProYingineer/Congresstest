"""Database helpers: connection, migrations, running audited SQL files."""
from __future__ import annotations

import json
import logging
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path

import psycopg

from .config import REPO_ROOT, settings

log = logging.getLogger(__name__)
DB_DIR = REPO_ROOT / "db"


def connect(url: str | None = None) -> psycopg.Connection:
    return psycopg.connect(url or settings.database_url, autocommit=False)


def _render(sql: str, variables: dict[str, object]) -> str:
    """Make psql-flavoured scripts runnable through psycopg.

    Drops psql meta-command lines (\\if, \\set, ...) and substitutes :name
    variables (only those passed in `variables`; never user input).
    """
    lines = [ln for ln in sql.splitlines() if not ln.lstrip().startswith("\\")]
    out = "\n".join(lines)
    for k, v in variables.items():
        out = re.sub(rf"(?<!:):{re.escape(k)}\b", str(v), out)
    return out


def run_sql_file(conn: psycopg.Connection, path: Path, **variables) -> None:
    sql = _render(path.read_text(encoding="utf-8"), variables)
    log.info("running %s", path.relative_to(REPO_ROOT))
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()


def migrate(conn: psycopg.Connection) -> list[str]:
    applied: list[str] = []
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (filename TEXT PRIMARY KEY,"
                  " applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())")
    conn.commit()
    done = {r[0] for r in conn.execute("SELECT filename FROM schema_migrations")}
    for f in sorted((DB_DIR / "migrations").glob("*.sql")):
        if f.name in done:
            continue
        run_sql_file(conn, f)
        conn.execute("INSERT INTO schema_migrations (filename) VALUES (%s)", (f.name,))
        conn.commit()
        applied.append(f.name)
    return applied


def git_sha() -> str | None:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT,
                                       stderr=subprocess.DEVNULL, text=True).strip()
    except Exception:
        return None


@contextmanager
def pipeline_run(conn: psycopg.Connection, step: str, **params):
    stats: dict = {}
    run_id = conn.execute(
        "INSERT INTO pipeline_runs (step, params, git_sha) VALUES (%s, %s, %s) RETURNING run_id",
        (step, json.dumps(params, ensure_ascii=False), git_sha()),
    ).fetchone()[0]
    conn.commit()
    try:
        yield stats
        conn.commit()
    except Exception:
        conn.rollback()
        stats["error"] = True
        raise
    finally:
        conn.execute("UPDATE pipeline_runs SET finished_at = NOW(), stats = %s WHERE run_id = %s",
                     (json.dumps(stats, ensure_ascii=False, default=str), run_id))
        conn.commit()
