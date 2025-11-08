from __future__ import annotations
import sys, time
from typing import Iterable, Sequence
import oracledb
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import box

console = Console(highlight=False)

def connect(dsn: str, user: str, password: str):
    return oracledb.connect(user=user, password=password, dsn=dsn)

def one(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params or {})
        return cur.fetchone()

def all_rows(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params or {})
        return cur.fetchall()

def run_plsql(conn, plsql: str, binds: dict | None = None):
    with conn.cursor() as cur:
        cur.execute(plsql, binds or {})
    conn.commit()

def stop_job(conn, owner: str, job_name: str, immediate: bool = False):
    plsql = '''
DECLARE
  h1 NUMBER;
BEGIN
  h1 := DBMS_DATAPUMP.ATTACH(job_name => :jname, job_owner => :jowner);
  DBMS_DATAPUMP.STOP_JOB(h1, %s);
  DBMS_DATAPUMP.DETACH(h1);
END;''' % ("1" if immediate else "0")
    run_plsql(conn, plsql, {"jname": job_name, "jowner": owner})

def dba_jobs(conn, like: str | None = None):
    sql = '''SELECT owner_name, job_name, operation, job_mode, state, attached_sessions
             FROM dba_datapump_jobs'''
    params = {}
    if like:
        sql += " WHERE job_name LIKE :p"
        params["p"] = like
    sql += " ORDER BY 1,2"
    return all_rows(conn, sql, params)

def list_dp_dir(conn, dpdir: str, like: str | None = None) -> list[tuple[str, str, int, str]]:
    # returns (filename, type, bytes, mtime)
    sql = '''
SELECT filename, type, filesize, TO_CHAR(mtime, 'YYYY-MM-DD HH24:MI:SS')
FROM TABLE(rdsadmin.rds_file_util.listdir(p_directory => :d))'''
    rows = all_rows(conn, sql, {"d": dpdir})
    out = []
    for f, t, sz, mt in rows:
        if like and f is not None and like not in f:
            continue
        out.append((f, t, int(sz or 0), mt))
    return out

def render_files_table(title: str, files: Sequence[tuple[str, str, int, str]]):
    tbl = Table(title=title, box=box.MINIMAL_HEAVY_HEAD)
    tbl.add_column("File")
    tbl.add_column("Type", style="cyan")
    tbl.add_column("Size (MB)", justify="right")
    tbl.add_column("Modified", style="dim")
    for f, t, sz, mt in files:
        if f is None:
            continue
        tbl.add_row(f, t, f"{sz/1024/1024:.1f}", mt or "")
    console.print(tbl)

def tail_dbtask_log(conn, task_id: str, follow: bool = True, poll=2.0):
    # BDUMP contains dbtask-<taskid>.log
    log_name = f"dbtask-{task_id}.log"
    seen = 0
    while True:
        rows = all_rows(conn, '''
            SELECT line
            FROM TABLE(rdsadmin.rds_file_util.read_text_file('BDUMP', :fname))
        ''', {"fname": log_name})
        lines = [r[0] for r in rows]
        for line in lines[seen:]:
            console.print(line, end="")
        if not follow:
            break
        seen = len(lines)
        time.sleep(poll)

def panel_ok(msg: str):
    console.print(Panel.fit(f"✅ {msg}", style="green"))

def panel_info(msg: str):
    console.print(Panel.fit(f"ℹ️  {msg}", style="blue"))

def panel_warn(msg: str):
    console.print(Panel.fit(f"⚠️  {msg}", style="yellow"))

def panel_err(msg: str):
    console.print(Panel.fit(f"❌ {msg}", style="red"))
