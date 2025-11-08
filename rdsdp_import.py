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
  DBMS_DATAPUMP.METADATA_FILTER(h1, 'SCHEMA_EXPR', '= '''' || :source_schema || '''');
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
