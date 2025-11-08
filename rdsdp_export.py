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
