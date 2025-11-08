# RDS Data Pump → S3 / ← S3 Tooling (Export/Import/Admin)

**Owner handoff package** — includes full source code, `pyproject.toml` (for `uv`), usage examples, and design notes.

---

## 0) High-level intent

Build a pair of Python 3.12 CLIs to **export an Oracle schema from RDS to S3** and **import it into another DB**, with robust **monitoring**, **cleanup**, **table-level include/exclude**, **dry-run**, and **pretty output**. Add an admin CLI for **killall jobs** and **space reporting**.

**Why these tools:** Make repeatable, auditable, and ops-friendly flows that wrap Oracle Data Pump (`DBMS_DATAPUMP`) and RDS S3 helpers (`rdsadmin.rdsadmin_s3_tasks`) with minimal blast radius and great UX.

---

## 1) Components overview

- `rdsdp_common.py`
  - Connection helper (`python-oracledb`), thin execution helpers.
  - RDS file listing (`rdsadmin.rds_file_util.listdir`) + pretty tables via **Rich**.
  - `tail_dbtask_log()` to follow RDS S3 task logs (BDUMP: `dbtask-<id>.log`).
  - Panels (`✅/ℹ️/⚠️/❌`) for consistent messaging.

- `rdsdp_export.py`
  - Start **schema-mode export** (`DBMS_DATAPUMP.OPEN('EXPORT','SCHEMA')`).
  - Add `%U` dump pieces + log; set `COMPRESSION` + `PARALLEL`.
  - **INCLUDE/EXCLUDE** filters (exact names + LIKE patterns).
  - Optional **S3 upload** via `rdsadmin_s3_tasks.upload_to_s3()`.
  - `status`, `stop`, `cleanup`, `--dry-run` and Rich output.

- `rdsdp_import.py`
  - Optional **S3 download** via `rdsadmin_s3_tasks.download_from_s3()`.
  - **Auto-enumerates all dump pieces** in `DATA_PUMP_DIR` by `--dump-prefix`.
  - Schema remap + table **INCLUDE/EXCLUDE** filters.
  - **GRANTS/STATISTICS** toggles (implemented with metadata excludes).
  - **Disable constraints** during import (transform), then **post-rebuild**:
    - Enable constraints `NOVALIDATE`, optional `VALIDATE`.
    - Rebuild **UNUSABLE** indexes (ONLINE if possible).
    - Optional `DBMS_STATS.GATHER_SCHEMA_STATS`.
  - `status`, `stop`, `cleanup`, `--dry-run`, Rich output.

- `rdsdp_admin.py`
  - `killall` — stop/detach **all** Data Pump jobs (optionally `--immediate`).
  - `space` — show **per-prefix** and **total** space in `DATA_PUMP_DIR`.
  - `ls` — list files with optional filter.

- `pyproject.toml`
  - `uv`-friendly project with console scripts:
    - `rdsdp-export`, `rdsdp-import`, `rdsdp-admin`

---

## 2) Setup

```bash
# optional: create and activate a venv first
uv venv
source .venv/bin/activate

# install in editable mode
uv pip install -e .
```

**Requirements**
- Python ≥ 3.12
- `python-oracledb` (thin mode works)
- `rich`
- RDS instance w/ IAM role that permits S3 read/write for chosen bucket/prefix
- Database user with access to Data Pump and RDS admin packages

---

## 3) Usage Highlights

### Export → S3 (with includes, excludes, dry-run first)
```bash
rdsdp-export --dsn "host:1521/ORCLPDB1" --user master --password '***'   start   --schema HAYSTACK_OWNER_DEV_1   --job-name HSD1_TO_S3_2025_11_07   --dump-prefix export_hsd   --parallel 8   --compression ALL   --include-table BIG_FACT   --include-like 'DIM_%'   --exclude-like 'TMP_%'   --upload-bucket abbvie-rd-haystack-common-storage-dev   --s3-prefix DB-Transfer/explorer/   --follow-tasklog   --dry-run
```

### Import ← S3 (auto enumerate pieces, post-rebuild)
```bash
rdsdp-import --dsn "target:1521/ORCLPDB1" --user master --password '***'   start   --job-name IMPORT_HSD1_TO_DEP_2025_11_07   --dpdir DATA_PUMP_DIR   --dump-prefix export_hsd   --log-filename export_hsd.imp.log   --source-schema HAYSTACK_OWNER_DEV_1   --dest-schema   HAYSTACK_OWNER_DEP   --statistics exclude   --grants include   --disable-constraints   --post-rebuild --validate-constraints --gather-stats   --download-bucket abbvie-rd-haystack-common-storage-dev   --s3-prefix DB-Transfer/explorer/   --follow-tasklog
```

### Admin
```bash
# Space by prefix and total
rdsdp-admin --dsn host:1521/ORCLPDB1 --user master --password '***' space

# List
rdsdp-admin --dsn host:1521/ORCLPDB1 --user master --password '***' ls --like export_hsd

# Stop everything (careful)
rdsdp-admin --dsn host:1521/ORCLPDB1 --user master --password '***' killall --immediate
```

---

## 4) Code

### `pyproject.toml`
```toml
[project]
name = "rds-datapump-tools"
version = "0.1.0"
description = "Oracle RDS Data Pump to/from S3 with pretty CLIs"
requires-python = ">=3.12"
dependencies = [
  "python-oracledb>=2.0.0",
  "rich>=13.7.0",
]

[project.scripts]
rdsdp-export = "rdsdp_export:main"
rdsdp-import = "rdsdp_import:main"
rdsdp-admin  = "rdsdp_admin:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
```

---

### `rdsdp_common.py`
```python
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
```

---

### `rdsdp_export.py`
```python
from __future__ import annotations
import argparse
from rdsdp_common import (
    connect, run_plsql, dba_jobs, stop_job, list_dp_dir, render_files_table,
    tail_dbtask_log, panel_ok, panel_info, panel_warn, panel_err, console
)

# Compose METADATA_FILTER calls for tables include/exclude
def build_table_filter_block(include_tables: list[str], include_like: list[str],
                             exclude_tables: list[str], exclude_like: list[str]) -> str:
    """
    Data Pump API ANDs filters together. Strategy:
      - If include_* provided -> restrict first (NAME_EXPR IN / LIKE)
      - Then apply NOT IN / NOT LIKE as separate filters
    """
    lines = []
    def q(s: str) -> str: return s.replace("'", "''")

    if include_tables:
        inlist = ", ".join(f"'{q(t)}'" for t in include_tables)
        lines.append(f"  DBMS_DATAPUMP.METADATA_FILTER(h1, 'NAME_EXPR', 'IN ({inlist})', 'TABLE');")
    for pat in include_like or []:
        lines.append(f"  DBMS_DATAPUMP.METADATA_FILTER(h1, 'NAME_EXPR', 'LIKE ''{q(pat)}''', 'TABLE');")

    if exclude_tables:
        notin = ", ".join(f"'{q(t)}'" for t in exclude_tables)
        lines.append(f"  DBMS_DATAPUMP.METADATA_FILTER(h1, 'NAME_EXPR', 'NOT IN ({notin})', 'TABLE');")
    for pat in exclude_like or []:
        lines.append(f"  DBMS_DATAPUMP.METADATA_FILTER(h1, 'NAME_EXPR', 'NOT LIKE ''{q(pat)}''', 'TABLE');")

    return "\n".join(lines)

EXPORT_BLOCK_TEMPLATE = '''
DECLARE
  h1 NUMBER;
BEGIN
  h1 := DBMS_DATAPUMP.OPEN(
          operation => 'EXPORT',
          job_mode  => 'SCHEMA',
          job_name  => :job_name,
          version   => 'LATEST');

  DBMS_DATAPUMP.SET_PARALLEL(h1, :deg);

  -- dump pieces
  DBMS_DATAPUMP.ADD_FILE(h1, :dump_prefix || '%U.dmp', :dpdir, reusefile => 1);
  DBMS_DATAPUMP.ADD_FILE(h1, :dump_prefix || '.log',   :dpdir, filetype => DBMS_DATAPUMP.KU$_FILE_TYPE_LOG_FILE, reusefile => 1);

  DBMS_DATAPUMP.SET_PARAMETER(h1, 'COMPRESSION', :compression);

  -- scope to schema
  DBMS_DATAPUMP.METADATA_FILTER(h1, 'SCHEMA_EXPR', '= ''' || :schema || '''');

{TABLE_FILTERS}

  DBMS_DATAPUMP.START_JOB(h1);
  DBMS_DATAPUMP.DETACH(h1);
END;
'''

UPLOAD_TO_S3_BLOCK = '''
DECLARE
  v_task_id VARCHAR2(4000);
BEGIN
  v_task_id := rdsadmin.rdsadmin_s3_tasks.upload_to_s3(
                 p_bucket_name    => :bucket,
                 p_prefix         => :s3_prefix,      -- S3 key prefix
                 p_s3_prefix      => NULL,
                 p_directory_name => :dpdir);
  :task_id := v_task_id;
END;
'''

CLEANUP_BLOCK = '''
BEGIN
  FOR r IN (SELECT filename
            FROM TABLE(rdsadmin.rds_file_util.listdir(:dpdir))
            WHERE type='file' AND (:prefix IS NULL OR filename LIKE :prefix || '%%'))
  LOOP
    UTL_FILE.FREMOVE(:dpdir, r.filename);
  END LOOP;
END;
'''

def start(args):
    conn = connect(args.dsn, args.user, args.password)

    table_filters = build_table_filter_block(
        include_tables=args.include_table or [],
        include_like=args.include_like or [],
        exclude_tables=args.exclude_table or [],
        exclude_like=args.exclude_like or [],
    )

    plsql = EXPORT_BLOCK_TEMPLATE.format(TABLE_FILTERS=table_filters or "  NULL;")

    console.rule("[bold]Export Plan")
    console.print(f"[bold]Job:[/bold] {args.job_name}")
    console.print(f"[bold]Schema:[/bold] {args.schema}")
    console.print(f"[bold]Dir:[/bold] {args.dpdir}")
    console.print(f"[bold]Dump prefix:[/bold] {args.dump_prefix}")
    console.print(f"[bold]Parallel:[/bold] {args.parallel}")
    console.print(f"[bold]Compression:[/bold] {args.compression}")
    if args.include_table or args.include_like:
        panel_info("INCLUDE tables active")
    if args.exclude_table or args.exclude_like:
        panel_warn("EXCLUDE tables active")

    if args.dry_run:
        panel_info("Dry-run: not executing DBMS_DATAPUMP.OPEN/START_JOB")
        console.print("[dim]PL/SQL block would be:[/dim]\n")
        console.print(plsql, soft_wrap=True)
        return

    run_plsql(conn, plsql, {
        "job_name": args.job_name,
        "deg": args.parallel,
        "dump_prefix": args.dump_prefix,
        "dpdir": args.dpdir,
        "compression": args.compression,
        "schema": args.schema
    })
    panel_ok(f"Export job '{args.job_name}' started 🚀")

    if args.upload_bucket:
        binds = {"bucket": args.upload_bucket, "s3_prefix": args.s3_prefix, "dpdir": args.dpdir, "task_id": conn.cursor().var(str)}
        with conn.cursor() as cur:
            cur.execute(UPLOAD_TO_S3_BLOCK, binds)
            task_id = binds["task_id"].getvalue()
        panel_info(f"S3 upload task started: [bold]{task_id}[/bold] 📤")
        if args.follow_tasklog:
            tail_dbtask_log(conn, task_id, follow=True)

def status(args):
    conn = connect(args.dsn, args.user, args.password)
    rows = dba_jobs(conn, like=args.like)
    if not rows:
        panel_info("No Data Pump jobs.")
        return
    tbl = Table(box=Table.box.MINIMAL_HEAVY_HEAD)
    for col in ["Owner", "Job", "Op", "Mode", "State", "Sessions"]:
        tbl.add_column(col)
    for owner, job, op, mode, state, sess in rows:
        tbl.add_row(owner, job, op, mode, state, str(sess))
    console.print(tbl)

def stop(args):
    conn = connect(args.dsn, args.user, args.password)
    stop_job(conn, args.owner, args.job_name, immediate=args.immediate)
    panel_ok("Stop signal sent")

def cleanup(args):
    conn = connect(args.dsn, args.user, args.password)
    if args.dry_run:
        panel_info(f"Dry-run: would delete files in {args.dpdir} with prefix '{args.prefix or '(any)'}'")
        files = list_dp_dir(conn, args.dpdir, like=args.prefix)
        render_files_table("Would Remove", files)
        return
    run_plsql(conn, CLEANUP_BLOCK, {"dpdir": args.dpdir, "prefix": args.prefix})
    panel_ok("Cleanup complete 🧹")

def main():
    p = argparse.ArgumentParser(prog="rdsdp-export", description="Export schema to DATA_PUMP_DIR and (optionally) upload to S3")
    p.add_argument("--dsn", required=True)
    p.add_argument("--user", required=True)
    p.add_argument("--password", required=True)

    sub = p.add_subparsers(dest="cmd", required=True)

    p_start = sub.add_parser("start", help="start export job")
    p_start.add_argument("--schema", required=True)
    p_start.add_argument("--job-name", required=True)
    p_start.add_argument("--dpdir", default="DATA_PUMP_DIR")
    p_start.add_argument("--dump-prefix", default="export_dump")
    p_start.add_argument("--parallel", type=int, default=4)
    p_start.add_argument("--compression", default="ALL", choices=["ALL","DATA_ONLY","METADATA_ONLY","NONE"])

    # include/exclude tables
    p_start.add_argument("--include-table", action="append", help="exact table name; repeatable")
    p_start.add_argument("--include-like",  action="append", help="LIKE pattern e.g. 'FOO%%'; repeatable")
    p_start.add_argument("--exclude-table", action="append", help="exact table name; repeatable")
    p_start.add_argument("--exclude-like",  action="append", help="NOT LIKE pattern e.g. 'TMP%%'; repeatable")

    # S3
    p_start.add_argument("--upload-bucket")
    p_start.add_argument("--s3-prefix", default="")
    p_start.add_argument("--follow-tasklog", action="store_true")

    p_start.add_argument("--dry-run", action="store_true")
    p_start.set_defaults(func=start)

    p_status = sub.add_parser("status", help="show datapump jobs")
    p_status.add_argument("--like")
    p_status.set_defaults(func=status)

    p_stop = sub.add_parser("stop", help="stop a job")
    p_stop.add_argument("--owner", required=True)
    p_stop.add_argument("--job-name", required=True)
    p_stop.add_argument("--immediate", action="store_true")
    p_stop.set_defaults(func=stop)

    p_clean = sub.add_parser("cleanup", help="remove files from DP dir")
    p_clean.add_argument("--dpdir", default="DATA_PUMP_DIR")
    p_clean.add_argument("--prefix")
    p_clean.add_argument("--dry-run", action="store_true")
    p_clean.set_defaults(func=cleanup)

    args = p.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()
```

---

### `rdsdp_import.py`
```python
from __future__ import annotations
import argparse
from rdsdp_common import (
    connect, run_plsql, dba_jobs, stop_job, list_dp_dir, render_files_table,
    tail_dbtask_log, panel_ok, panel_info, panel_warn, panel_err, console
)

def build_table_filter_block(include_tables, include_like, exclude_tables, exclude_like):
    lines = []
    def q(s: str) -> str: return s.replace("'", "''")

    if include_tables:
        inlist = ", ".join(f"'{q(t)}'" for t in include_tables)
        lines.append(f"  DBMS_DATAPUMP.METADATA_FILTER(h1, 'NAME_EXPR', 'IN ({inlist})', 'TABLE');")
    for pat in include_like or []:
        lines.append(f"  DBMS_DATAPUMP.METADATA_FILTER(h1, 'NAME_EXPR', 'LIKE ''{q(pat)}''', 'TABLE');")
    if exclude_tables:
        notin = ", ".join(f"'{q(t)}'" for t in exclude_tables)
        lines.append(f"  DBMS_DATAPUMP.METADATA_FILTER(h1, 'NAME_EXPR', 'NOT IN ({notin})', 'TABLE');")
    for pat in exclude_like or []:
        lines.append(f"  DBMS_DATAPUMP.METADATA_FILTER(h1, 'NAME_EXPR', 'NOT LIKE ''{q(pat)}''', 'TABLE');")
    return "\n".join(lines)

def build_metadata_exclude_block(exclude_grants: bool, exclude_statistics: bool) -> str:
    """
    Exclude GRANTS/STATISTICS as metadata object types.
    """
    paths = []
    if exclude_grants:
        paths.append("''GRANT''")
    if exclude_statistics:
        paths.append("''STATISTICS''")
    if not paths:
        return ""
    path_list = ", ".join(paths)
    return f"  DBMS_DATAPUMP.METADATA_FILTER(h1, 'EXCLUDE_PATH_EXPR', 'IN ({path_list})');"

IMPORT_BLOCK_TEMPLATE = '''
DECLARE
  h1 NUMBER;
BEGIN
  h1 := DBMS_DATAPUMP.OPEN(
          operation => 'IMPORT',
          job_mode  => 'SCHEMA',
          job_name  => :job_name,
          version   => 'LATEST');

  -- enumerate all dump pieces by prefix
  FOR r IN (
    SELECT filename
    FROM TABLE(rdsadmin.rds_file_util.listdir(:dpdir))
    WHERE type='file'
      AND filename LIKE :dump_prefix || '%%'
      AND UPPER(filename) LIKE '%%.DMP'
    ORDER BY filename
  ) LOOP
    DBMS_DATAPUMP.ADD_FILE(h1, r.filename, :dpdir);
  END LOOP;

  DBMS_DATAPUMP.ADD_FILE(h1, :log_filename, :dpdir,
    filetype => DBMS_DATAPUMP.KU$_FILE_TYPE_LOG_FILE, reusefile => 1);

  -- scope to source schema, remap to dest
  DBMS_DATAPUMP.METADATA_FILTER(h1, 'SCHEMA_EXPR', '= ''' || :source_schema || '''');
  DBMS_DATAPUMP.METADATA_REMAP(h1, 'REMAP_SCHEMA', :source_schema, :dest_schema);

{TABLE_FILTERS}
{EXCLUDE_BLOCK}

  IF :disable_constraints = 1 THEN
     DBMS_DATAPUMP.SET_PARAMETER(h1, 'TRANSFORM', 'DISABLE_CONSTRAINTS:Y');
  END IF;

  DBMS_DATAPUMP.START_JOB(h1);
  DBMS_DATAPUMP.DETACH(h1);
END;
'''

DOWNLOAD_FROM_S3_BLOCK = '''
DECLARE
  v_task_id VARCHAR2(4000);
BEGIN
  v_task_id := rdsadmin.rdsadmin_s3_tasks.download_from_s3(
                 p_bucket_name    => :bucket,
                 p_prefix         => :s3_prefix,
                 p_s3_prefix      => NULL,
                 p_directory_name => :dpdir);
  :task_id := v_task_id;
END;
'''

POST_REBUILD_BLOCK = '''
DECLARE
  v_owner  VARCHAR2(128) := :owner;

  -- Enable disabled constraints (NOVALIDATE first for speed, then VALIDATE)
BEGIN
  FOR c IN (
    SELECT owner, table_name, constraint_name, constraint_type
    FROM   all_constraints
    WHERE  owner = v_owner
      AND  status = 'DISABLED'
  ) LOOP
    EXECUTE IMMEDIATE 'ALTER TABLE '||c.owner||'.'||c.table_name||
                      ' ENABLE NOVALIDATE CONSTRAINT '||c.constraint_name;
  END LOOP;

  -- Now validate (can be expensive; leave optional)
  IF :do_validate = 1 THEN
    FOR c IN (
      SELECT owner, table_name, constraint_name
      FROM   all_constraints
      WHERE  owner = v_owner
        AND  status = 'ENABLED'
    ) LOOP
      BEGIN
        EXECUTE IMMEDIATE 'ALTER TABLE '||c.owner||'.'||c.table_name||
                          ' MODIFY CONSTRAINT '||c.constraint_name||' VALIDATE';
      EXCEPTION WHEN OTHERS THEN NULL;
      END;
    END LOOP;
  END IF;

  -- Rebuild unusable indexes
  FOR i IN (
    SELECT owner, index_name
    FROM   all_indexes
    WHERE  owner = v_owner
      AND  status = 'UNUSABLE'
  ) LOOP
    BEGIN
      EXECUTE IMMEDIATE 'ALTER INDEX '||i.owner||'.'||i.index_name||' REBUILD ONLINE';
    EXCEPTION WHEN OTHERS THEN
      EXECUTE IMMEDIATE 'ALTER INDEX '||i.owner||'.'||i.index_name||' REBUILD';
    END;
  END LOOP;

  -- Optionally gather stats
  IF :gather_stats = 1 THEN
    DBMS_STATS.GATHER_SCHEMA_STATS(ownname => v_owner, estimate_percent => DBMS_STATS.AUTO_SAMPLE_SIZE);
  END IF;
END;
'''

CLEANUP_BLOCK = '''
BEGIN
  FOR r IN (SELECT filename
            FROM TABLE(rdsadmin.rds_file_util.listdir(:dpdir))
            WHERE type='file' AND (:prefix IS NULL OR filename LIKE :prefix || '%%'))
  LOOP
    UTL_FILE.FREMOVE(:dpdir, r.filename);
  END LOOP;
END;
'''

def start(args):
    conn = connect(args.dsn, args.user, args.password)

    if args.download_bucket:
        if args.dry_run:
            panel_info(f"Dry-run: would download from s3://{args.download_bucket}/{args.s3_prefix} → {args.dpdir}")
        else:
            with conn.cursor() as cur:
                v = conn.cursor().var(str)
                cur.execute(DOWNLOAD_FROM_S3_BLOCK, {
                    "bucket": args.download_bucket, "s3_prefix": args.s3_prefix,
                    "dpdir": args.dpdir, "task_id": v
                })
                task_id = v.getvalue()
            panel_info(f"S3 download task started: [bold]{task_id}[/bold] 📥")
            if args.follow_tasklog:
                tail_dbtask_log(conn, task_id, follow=True)

    files = list_dp_dir(conn, args.dpdir, like=args.dump_prefix)
    files = [f for f in files if f[0] and f[0].lower().endswith(".dmp")]
    render_files_table("Dump pieces found", files)
    if not files:
        panel_warn("No .dmp files found with that prefix")

    table_filters = build_table_filter_block(
        include_tables=args.include_table or [],
        include_like=args.include_like or [],
        exclude_tables=args.exclude_table or [],
        exclude_like=args.exclude_like or [],
    )
    exclude_block = build_metadata_exclude_block(
        exclude_grants = (args.grants == "exclude"),
        exclude_statistics = (args.statistics == "exclude")
    )

    plsql = IMPORT_BLOCK_TEMPLATE.format(
        TABLE_FILTERS=(table_filters or "  NULL;"),
        EXCLUDE_BLOCK=(exclude_block or "  NULL;")
    )

    console.rule("[bold]Import Plan")
    console.print(f"[bold]Job:[/bold] {args.job_name}")
    console.print(f"[bold]Source schema:[/bold] {args.source_schema}")
    console.print(f"[bold]Dest schema:[/bold]   {args.dest_schema}")
    console.print(f"[bold]Dir:[/bold] {args.dpdir}")
    console.print(f"[bold]Dump prefix:[/bold] {args.dump_prefix}")
    console.print(f"[bold]Disable constraints during import:[/bold] {args.disable_constraints}")
    console.print(f"[bold]GRANTS:[/bold] {args.grants}   [bold]STATISTICS:[/bold] {args.statistics}")
    if args.include_table or args.include_like:
        panel_info("INCLUDE tables active")
    if args.exclude_table or args.exclude_like:
        panel_warn("EXCLUDE tables active")

    if args.dry_run:
        panel_info("Dry-run: not executing DBMS_DATAPUMP.OPEN/START_JOB")
        console.print("[dim]PL/SQL block would be:[/dim]\n")
        console.print(plsql, soft_wrap=True)
        return

    run_plsql(conn, plsql, {
        "job_name": args.job_name,
        "dpdir": args.dpdir,
        "dump_prefix": args.dump_prefix,
        "log_filename": args.log_filename,
        "source_schema": args.source_schema,
        "dest_schema": args.dest_schema,
        "disable_constraints": 1 if args.disable_constraints else 0
    })
    panel_ok(f"Import job '{args.job_name}' started 📦➡️📚")

    if args.post_rebuild:
        panel_info("Post-import: rebuilding indexes/constraints and (optionally) gathering stats …")
        run_plsql(conn, POST_REBUILD_BLOCK, {
            "owner": args.dest_schema,
            "do_validate": 1 if args.validate_constraints else 0,
            "gather_stats": 1 if args.gather_stats else 0
        })
        panel_ok("Post-import rebuild complete 🛠️")

def status(args):
    conn = connect(args.dsn, args.user, args.password)
    rows = dba_jobs(conn, like=args.like)
    if not rows:
        panel_info("No Data Pump jobs.")
        return
    from rich.table import Table
    tbl = Table(title="Data Pump Jobs", box=Table.box.MINIMAL_HEAVY_HEAD)
    for col in ["Owner", "Job", "Op", "Mode", "State", "Sessions"]:
        tbl.add_column(col)
    for owner, job, op, mode, state, sess in rows:
        tbl.add_row(owner, job, op, mode, state, str(sess))
    console.print(tbl)

def stop(args):
    conn = connect(args.dsn, args.user, args.password)
    stop_job(conn, args.owner, args.job_name, immediate=args.immediate)
    panel_ok("Stop signal sent")

def cleanup(args):
    conn = connect(args.dsn, args.user, args.password)
    if args.dry_run:
        panel_info(f"Dry-run: would delete files in {args.dpdir} with prefix '{args.prefix or '(any)'}'")
        files = list_dp_dir(conn, args.dpdir, like=args.prefix)
        render_files_table("Would Remove", files)
        return
    run_plsql(conn, CLEANUP_BLOCK, {"dpdir": args.dpdir, "prefix": args.prefix})
    panel_ok("Cleanup complete 🧹")

def main():
    p = argparse.ArgumentParser(prog="rdsdp-import", description="Import schema from S3/DP dir into destination schema")
    p.add_argument("--dsn", required=True)
    p.add_argument("--user", required=True)
    p.add_argument("--password", required=True)

    sub = p.add_subparsers(dest="cmd", required=True)

    p_start = sub.add_parser("start", help="start import job")
    p_start.add_argument("--job-name", required=True)
    p_start.add_argument("--dpdir", default="DATA_PUMP_DIR")
    p_start.add_argument("--dump-prefix", required=True, help="prefix of dump pieces, e.g. export_hsd")
    p_start.add_argument("--log-filename",  default="import.log")
    p_start.add_argument("--source-schema", required=True)
    p_start.add_argument("--dest-schema",   required=True)

    # include/exclude tables
    p_start.add_argument("--include-table", action="append", help="exact table name; repeatable")
    p_start.add_argument("--include-like",  action="append", help="LIKE pattern e.g. 'FOO%%'; repeatable")
    p_start.add_argument("--exclude-table", action="append", help="exact table name; repeatable")
    p_start.add_argument("--exclude-like",  action="append", help="NOT LIKE pattern e.g. 'TMP%%'; repeatable")

    # metadata toggles
    p_start.add_argument("--grants", choices=["include","exclude"], default="include",
                         help="include/exclude object grants metadata")
    p_start.add_argument("--statistics", choices=["include","exclude"], default="include",
                         help="include/exclude optimizer statistics metadata")

    # import behavior
    p_start.add_argument("--disable-constraints", action="store_true",
                         help="set transform DISABLE_CONSTRAINTS:Y during import")

    # post-import repair
    p_start.add_argument("--post-rebuild", action="store_true",
                         help="after import, enable constraints, rebuild unusable indexes, optional stats")
    p_start.add_argument("--validate-constraints", action="store_true",
                         help="after NOVALIDATE enable, issue VALIDATE (can be expensive)")
    p_start.add_argument("--gather-stats", action="store_true",
                         help="run DBMS_STATS.GATHER_SCHEMA_STATS on dest schema after import")

    # S3 download
    p_start.add_argument("--download-bucket")
    p_start.add_argument("--s3-prefix", default="")
    p_start.add_argument("--follow-tasklog", action="store_true")

    p_start.add_argument("--dry-run", action="store_true")
    p_start.set_defaults(func=start)

    p_status = sub.add_parser("status", help="show datapump jobs")
    p_status.add_argument("--like")
    p_status.set_defaults(func=status)

    p_stop = sub.add_parser("stop", help="stop a job")
    p_stop.add_argument("--owner", required=True)
    p_stop.add_argument("--job-name", required=True)
    p_stop.add_argument("--immediate", action="store_true")
    p_stop.set_defaults(func=stop)

    p_clean = sub.add_parser("cleanup", help="remove files from DP dir")
    p_clean.add_argument("--dpdir", default="DATA_PUMP_DIR")
    p_clean.add_argument("--prefix")
    p_clean.add_argument("--dry-run", action="store_true")
    p_clean.set_defaults(func=cleanup)

    args = p.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()
```

---

### `rdsdp_admin.py`
```python
from __future__ import annotations
import argparse
from collections import defaultdict
from rdsdp_common import (
    connect, dba_jobs, stop_job, list_dp_dir, render_files_table,
    panel_ok, panel_info, panel_warn, panel_err, console
)

def killall(args):
    conn = connect(args.dsn, args.user, args.password)
    rows = dba_jobs(conn)
    if not rows:
        panel_info("No Data Pump jobs to stop.")
        return
    for owner, job, op, mode, state, sess in rows:
        try:
            stop_job(conn, owner, job, immediate=args.immediate)
            panel_ok(f"Stopped {owner}.{job} ({op}/{mode}, {state})")
        except Exception as ex:
            panel_err(f"Failed stopping {owner}.{job}: {ex}")

def space(args):
    conn = connect(args.dsn, args.user, args.password)
    files = list_dp_dir(conn, args.dpdir)
    # Summaries
    total_bytes = sum(sz for _, t, sz, _ in files if t == 'file')
    # Group by prefix (before trailing piece digits)
    buckets = defaultdict(int)
    for fname, t, sz, _ in files:
        if t != 'file' or not fname:
            continue
        base = fname.split('.', 1)[0]
        stem = base.rstrip('0123456789')
        buckets[stem or base] += sz

    render_files_table(f"Files in {args.dpdir}", files)

    from rich.table import Table
    tbl = Table(title="Space by Prefix", show_lines=False)
    tbl.add_column("Prefix")
    tbl.add_column("Size (MB)", justify="right")
    for k, v in sorted(buckets.items(), key=lambda kv: kv[0]):
        tbl.add_row(k, f"{v/1024/1024:.1f}")
    console.print(tbl)

    gb = total_bytes/1024/1024/1024
    panel_info(f"Total size in {args.dpdir}: {gb:.2f} GB 💾")

def ls(args):
    conn = connect(args.dsn, args.user, args.password)
    files = list_dp_dir(conn, args.dpdir, like=args.like)
    render_files_table(f"Listing {args.dpdir} (filter={args.like or '—'})", files)

def main():
    p = argparse.ArgumentParser(prog="rdsdp-admin", description="Admin utilities for RDS Data Pump")
    p.add_argument("--dsn", required=True)
    p.add_argument("--user", required=True)
    p.add_argument("--password", required=True)

    sub = p.add_subparsers(dest="cmd", required=True)

    p_kill = sub.add_parser("killall", help="stop all datapump jobs")
    p_kill.add_argument("--immediate", action="store_true")
    p_kill.set_defaults(func=killall)

    p_space = sub.add_parser("space", help="show space usage in DATA_PUMP_DIR")
    p_space.add_argument("--dpdir", default="DATA_PUMP_DIR")
    p_space.set_defaults(func=space)

    p_ls = sub.add_parser("ls", help="list files in DATA_PUMP_DIR")
    p_ls.add_argument("--dpdir", default="DATA_PUMP_DIR")
    p_ls.add_argument("--like")
    p_ls.set_defaults(func=ls)

    args = p.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()
```

---

## 5) Design & Ops Notes

- **INCLUDE/EXCLUDE precedence**: Data Pump ANDs filters; we add INCLUDE first, then EXCLUDE to subtract.
- **GRANTS/STATISTICS toggles**: implemented with `EXCLUDE_PATH_EXPR` (`GRANT`, `STATISTICS`), mirroring `impdp EXCLUDE=…` behavior.
- **Post-import repair**:
  - `ENABLE NOVALIDATE` for speed; `--validate-constraints` to fully validate.
  - Rebuild **UNUSABLE** indexes; `ONLINE` attempted first.
  - `--gather-stats` to ensure the CBO sees fresh data characteristics.
- **Parallelism & pieces**: `%U` pieces on export; import enumerates all `.dmp` files whose name starts with `--dump-prefix`.
- **S3 task monitoring**: `--follow-tasklog` tails `BDUMP/dbtask-<taskid>.log` for upload/download.
- **Cleanup safety**: `--dry-run` shows what would be removed; prefix filters recommended.

---

## 6) Open questions / next steps for implementers

- Add `--json` output for CI parsing.
- Add object-type toggles (e.g., `EXCLUDE=INDEX`, etc.) as CLI flags.
- Optional retry logic around RDS S3 tasks.
- Config file support (`.toml`/`.yaml`) for repeatable pipelines.
