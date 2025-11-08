from __future__ import annotations
import argparse
import os
from pathlib import Path
from rdsdp_common import (
    connect, run_plsql, dba_jobs, stop_job, list_dp_dir, render_files_table,
    tail_dbtask_log, panel_ok, panel_info, panel_warn, panel_err, console,
    setup_logging, setup_signal_handlers, load_config, merge_config,
    retry_on_failure, monitor_job_progress, UserCancellation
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
  DBMS_DATAPUMP.METADATA_FILTER(h1, 'SCHEMA_EXPR', '= '''' || :schema || '''');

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

def start(args, config, logger):
    """Start export job with logging, retry, and progress monitoring."""
    # Get database connection details
    db_config = config.get('database', {})
    dsn = args.dsn or db_config.get('dsn')
    user = args.user or db_config.get('user')
    password = db_config.get('password')

    if not all([dsn, user, password]):
        panel_err("Missing required database credentials (dsn, user, password)")
        return

    logger.info(f"Connecting to {dsn} as {user}")
    conn = connect(dsn, user, password)
    logger.info("Connected successfully")

    # Get export config with CLI overrides
    export_config = config.get('export', {})
    parallel = args.parallel if hasattr(args, 'parallel') and args.parallel else export_config.get('parallel', 4)
    compression = args.compression if hasattr(args, 'compression') and args.compression else export_config.get('compression', 'ALL')
    dpdir = args.dpdir if hasattr(args, 'dpdir') and args.dpdir else export_config.get('dpdir', 'DATA_PUMP_DIR')
    dump_prefix = args.dump_prefix if hasattr(args, 'dump_prefix') and args.dump_prefix else export_config.get('dump_prefix', 'export_dump')
    upload_bucket = args.upload_bucket if hasattr(args, 'upload_bucket') and args.upload_bucket else export_config.get('bucket')
    s3_prefix = args.s3_prefix if hasattr(args, 's3_prefix') and args.s3_prefix else export_config.get('s3_prefix', '')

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
    console.print(f"[bold]Dir:[/bold] {dpdir}")
    console.print(f"[bold]Dump prefix:[/bold] {dump_prefix}")
    console.print(f"[bold]Parallel:[/bold] {parallel}")
    console.print(f"[bold]Compression:[/bold] {compression}")
    if args.include_table or args.include_like:
        panel_info("INCLUDE tables active")
    if args.exclude_table or args.exclude_like:
        panel_warn("EXCLUDE tables active")

    logger.info(f"Export plan: job={args.job_name}, schema={args.schema}, parallel={parallel}")

    if args.dry_run:
        panel_info("Dry-run: not executing DBMS_DATAPUMP.OPEN/START_JOB")
        console.print("[dim]PL/SQL block would be:[/dim]\n")
        console.print(plsql, soft_wrap=True)
        logger.info("Dry-run mode - no execution")
        return

    # Execute export with retry logic
    @retry_on_failure(max_attempts=3, delay=5, logger=logger)
    def execute_export():
        logger.info("Starting Data Pump export job")
        run_plsql(conn, plsql, {
            "job_name": args.job_name,
            "deg": parallel,
            "dump_prefix": dump_prefix,
            "dpdir": dpdir,
            "compression": compression,
            "schema": args.schema
        })
        logger.info(f"Export job '{args.job_name}' started successfully")

    try:
        execute_export()
        panel_ok(f"Export job '{args.job_name}' started 🚀")

        # Monitor progress if requested
        if args.follow:
            logger.info("Starting progress monitoring")
            monitor_job_progress(conn, args.job_name, "Export", logger)

        # S3 upload with retry
        if upload_bucket:
            @retry_on_failure(max_attempts=3, delay=10, logger=logger)
            def execute_upload():
                logger.info(f"Starting S3 upload to {upload_bucket}/{s3_prefix}")
                binds = {"bucket": upload_bucket, "s3_prefix": s3_prefix, "dpdir": dpdir, "task_id": conn.cursor().var(str)}
                with conn.cursor() as cur:
                    cur.execute(UPLOAD_TO_S3_BLOCK, binds)
                    task_id = binds["task_id"].getvalue()
                logger.info(f"S3 upload task started: {task_id}")
                return task_id

            task_id = execute_upload()
            panel_info(f"S3 upload task started: [bold]{task_id}[/bold] 📤")

            if args.follow_tasklog:
                logger.info("Following S3 task log")
                tail_dbtask_log(conn, task_id, follow=True, logger=logger)

    except UserCancellation:
        logger.warning("Export operation cancelled by user")
        panel_warn("Operation cancelled")
    except Exception as e:
        logger.error(f"Export failed: {e}", exc_info=True)
        panel_err(f"Export failed: {e}")
        raise

def status(args, config, logger):
    """Show Data Pump job status."""
    db_config = config.get('database', {})
    dsn = args.dsn or db_config.get('dsn')
    user = args.user or db_config.get('user')
    password = db_config.get('password')

    logger.info(f"Checking job status on {dsn}")
    conn = connect(dsn, user, password)
    rows = dba_jobs(conn, like=args.like)

    if not rows:
        panel_info("No Data Pump jobs.")
        logger.info("No jobs found")
        return

    from rich.table import Table as RichTable
    tbl = RichTable(box=RichTable.box.MINIMAL_HEAVY_HEAD)
    for col in ["Owner", "Job", "Op", "Mode", "State", "Sessions"]:
        tbl.add_column(col)
    for owner, job, op, mode, state, sess in rows:
        tbl.add_row(owner, job, op, mode, state, str(sess))
    console.print(tbl)
    logger.info(f"Found {len(rows)} job(s)")

def stop(args, config, logger):
    """Stop a Data Pump job."""
    db_config = config.get('database', {})
    dsn = args.dsn or db_config.get('dsn')
    user = args.user or db_config.get('user')
    password = db_config.get('password')

    logger.info(f"Stopping job {args.owner}.{args.job_name} (immediate={args.immediate})")
    conn = connect(dsn, user, password)
    stop_job(conn, args.owner, args.job_name, immediate=args.immediate)
    panel_ok("Stop signal sent")
    logger.info("Stop signal sent successfully")

def cleanup(args, config, logger):
    """Cleanup dump files from Data Pump directory."""
    db_config = config.get('database', {})
    dsn = args.dsn or db_config.get('dsn')
    user = args.user or db_config.get('user')
    password = db_config.get('password')

    export_config = config.get('export', {})
    dpdir = args.dpdir or export_config.get('dpdir', 'DATA_PUMP_DIR')

    logger.info(f"Cleanup: dpdir={dpdir}, prefix={args.prefix}, dry_run={args.dry_run}")
    conn = connect(dsn, user, password)

    if args.dry_run:
        panel_info(f"Dry-run: would delete files in {dpdir} with prefix '{args.prefix or '(any)'}'")
        files = list_dp_dir(conn, dpdir, like=args.prefix)
        render_files_table("Would Remove", files)
        logger.info(f"Dry-run: found {len(files)} files to remove")
        return

    run_plsql(conn, CLEANUP_BLOCK, {"dpdir": dpdir, "prefix": args.prefix})
    panel_ok("Cleanup complete 🧹")
    logger.info("Cleanup completed successfully")

def main():
    # Setup signal handlers for Ctrl+C
    setup_signal_handlers()

    p = argparse.ArgumentParser(
        prog="rdsdp-export",
        description="Export schema to DATA_PUMP_DIR and (optionally) upload to S3"
    )

    # Global arguments
    p.add_argument("--config", type=Path, default=Path("config.toml"), help="Path to TOML config file")
    p.add_argument("--dsn", help="Override DSN from config")
    p.add_argument("--user", help="Override user from config")
    # Password from ORACLE_PASSWORD env var

    sub = p.add_subparsers(dest="cmd", required=True)

    # Start subcommand
    p_start = sub.add_parser("start", help="start export job")
    p_start.add_argument("--schema", required=True)
    p_start.add_argument("--job-name", required=True)
    p_start.add_argument("--dpdir", help="Override dpdir from config")
    p_start.add_argument("--dump-prefix", help="Override dump prefix from config")
    p_start.add_argument("--parallel", type=int, help="Override parallel from config")
    p_start.add_argument("--compression", choices=["ALL","DATA_ONLY","METADATA_ONLY","NONE"], help="Override compression from config")

    # include/exclude tables
    p_start.add_argument("--include-table", action="append", help="exact table name; repeatable")
    p_start.add_argument("--include-like",  action="append", help="LIKE pattern e.g. 'FOO%%'; repeatable")
    p_start.add_argument("--exclude-table", action="append", help="exact table name; repeatable")
    p_start.add_argument("--exclude-like",  action="append", help="NOT LIKE pattern e.g. 'TMP%%'; repeatable")

    # S3
    p_start.add_argument("--upload-bucket", help="Override S3 bucket from config")
    p_start.add_argument("--s3-prefix", help="Override S3 prefix from config")
    p_start.add_argument("--follow-tasklog", action="store_true", help="Follow S3 task log")
    p_start.add_argument("--follow", action="store_true", help="Monitor job progress")

    p_start.add_argument("--dry-run", action="store_true")
    p_start.set_defaults(func=start)

    # Status subcommand
    p_status = sub.add_parser("status", help="show datapump jobs")
    p_status.add_argument("--like", help="Filter jobs by name pattern")
    p_status.set_defaults(func=status)

    # Stop subcommand
    p_stop = sub.add_parser("stop", help="stop a job")
    p_stop.add_argument("--owner", required=True)
    p_stop.add_argument("--job-name", required=True)
    p_stop.add_argument("--immediate", action="store_true")
    p_stop.set_defaults(func=stop)

    # Cleanup subcommand
    p_clean = sub.add_parser("cleanup", help="remove files from DP dir")
    p_clean.add_argument("--dpdir", help="Override dpdir from config")
    p_clean.add_argument("--prefix", help="File prefix to clean up")
    p_clean.add_argument("--dry-run", action="store_true")
    p_clean.set_defaults(func=cleanup)

    args = p.parse_args()

    # Setup logging
    logger = setup_logging('export')
    logger.info(f"rdsdp-export started with command: {args.cmd}")

    # Load configuration
    config = load_config(args.config)
    config = merge_config(config, args)

    try:
        # Execute command
        args.func(args, config, logger)
        logger.info("Command completed successfully")
    except UserCancellation:
        logger.warning("Command cancelled by user")
    except Exception as e:
        logger.error(f"Command failed: {e}", exc_info=True)
        raise

if __name__ == "__main__":
    main()
