from __future__ import annotations
import sys, time, signal, os
import logging
from datetime import datetime
from pathlib import Path
from typing import Iterable, Sequence
from functools import wraps
import oracledb
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import box
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeRemainingColumn

console = Console(highlight=False)

# ============================================================================
# Logging Setup
# ============================================================================

def setup_logging(operation: str, log_dir: Path = Path("./logs")) -> logging.Logger:
    """Setup simple file and console logging."""
    log_dir.mkdir(exist_ok=True)
    log_file = log_dir / f"rdsdp_{operation}_{datetime.now():%Y%m%d_%H%M%S}.log"

    # Create logger
    logger = logging.getLogger(f"rdsdp.{operation}")
    logger.setLevel(logging.INFO)

    # File handler
    file_handler = logging.FileHandler(log_file)
    file_handler.setFormatter(logging.Formatter(
        '%(asctime)s - %(levelname)s - %(message)s'
    ))

    # Console handler - only warnings and errors
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.WARNING)
    console_handler.setFormatter(logging.Formatter('%(levelname)s: %(message)s'))

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    logger.info(f"Logging started: {log_file}")
    return logger

# ============================================================================
# User Cancellation Support
# ============================================================================

class UserCancellation(Exception):
    """Raised when user cancels operation with Ctrl+C."""
    pass

def setup_signal_handlers():
    """Setup Ctrl+C handler for graceful shutdown."""
    def signal_handler(sig, frame):
        console.print("\n[yellow]⚠️  Operation cancelled by user[/yellow]")
        raise UserCancellation("User cancelled operation")

    signal.signal(signal.SIGINT, signal_handler)

# ============================================================================
# TOML Configuration Loading
# ============================================================================

def load_config(config_path: Path) -> dict:
    """
    Load configuration from TOML file.

    Args:
        config_path: Path to TOML configuration file

    Returns:
        Dictionary of configuration values
    """
    if not config_path.exists():
        return {}

    try:
        # Python 3.11+ has tomllib built-in
        try:
            import tomllib
        except ImportError:
            # Fall back to tomli for Python 3.9-3.10
            import tomli as tomllib

        with open(config_path, 'rb') as f:
            config = tomllib.load(f)

        console.print(f"[dim]✓ Loaded config from: {config_path}[/dim]")
        return config

    except Exception as e:
        panel_warn(f"Failed to load config from {config_path}: {e}")
        return {}

def merge_config(config: dict, cli_args) -> dict:
    """
    Merge configuration with command-line arguments.
    CLI arguments take precedence over config file.

    Priority: CLI args > Environment variables > Config file > Defaults
    """
    final = config.copy() if config else {}

    # Database settings
    if 'database' not in final:
        final['database'] = {}

    # CLI overrides
    if hasattr(cli_args, 'dsn') and cli_args.dsn:
        final['database']['dsn'] = cli_args.dsn
    if hasattr(cli_args, 'user') and cli_args.user:
        final['database']['user'] = cli_args.user

    # Environment variable overrides/defaults
    if dsn := os.environ.get('ORACLE_DSN'):
        final['database'].setdefault('dsn', dsn)
    if user := os.environ.get('ORACLE_USER'):
        final['database'].setdefault('user', user)

    # Password always from environment
    final['database']['password'] = os.environ.get('ORACLE_PASSWORD')

    return final

# ============================================================================
# Retry Logic for S3 Operations
# ============================================================================

def retry_on_failure(max_attempts=3, delay=5, logger=None):
    """
    Simple retry decorator for S3 operations.

    Args:
        max_attempts: Maximum number of retry attempts
        delay: Base delay in seconds (uses exponential backoff)
        logger: Optional logger for retry messages
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_error = None
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_error = e
                    if attempt < max_attempts - 1:
                        wait_time = delay * (2 ** attempt)  # Exponential backoff
                        msg = f"Attempt {attempt + 1}/{max_attempts} failed: {e}. Retrying in {wait_time}s..."
                        if logger:
                            logger.warning(msg)
                        panel_warn(msg)
                        time.sleep(wait_time)
                    else:
                        msg = f"All {max_attempts} attempts failed: {e}"
                        if logger:
                            logger.error(msg)
                        panel_err(msg)
            raise last_error
        return wrapper
    return decorator

# ============================================================================
# Progress Monitoring
# ============================================================================

def monitor_job_progress(conn, job_name: str, operation: str, logger=None):
    """
    Monitor Data Pump job progress with progress bar.

    Args:
        conn: Database connection
        job_name: Name of the Data Pump job
        operation: Operation name (for display)
        logger: Optional logger
    """
    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[bold blue]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TimeRemainingColumn(),
        ) as progress:

            task = progress.add_task(f"{operation}: {job_name}", total=100)

            while True:
                status = get_job_status(conn, job_name)

                if status['state'] == 'EXECUTING':
                    pct = status.get('percent_complete', 0)
                    progress.update(task, completed=pct)

                    if logger:
                        logger.info(f"Job {job_name}: {pct:.1f}% complete")

                elif status['state'] in ('COMPLETED', 'STOPPED', 'NOT_RUNNING'):
                    progress.update(task, completed=100)
                    if logger:
                        logger.info(f"Job {job_name} completed with state: {status['state']}")
                    break

                time.sleep(2)

    except UserCancellation:
        if logger:
            logger.warning(f"Progress monitoring cancelled for {job_name}")
        raise

def get_job_status(conn, job_name: str) -> dict:
    """Get Data Pump job status including progress percentage."""
    sql = """
    SELECT j.state, j.job_mode,
           COALESCE(ROUND((l.sofar/NULLIF(l.totalwork, 0)) * 100, 2), 0) as percent_complete
    FROM dba_datapump_jobs j
    LEFT JOIN v$session_longops l ON l.opname = j.job_name AND l.totalwork > 0
    WHERE j.job_name = :job_name
    """
    try:
        row = one(conn, sql, {'job_name': job_name})
        if row:
            return {
                'state': row[0],
                'mode': row[1],
                'percent_complete': float(row[2] or 0)
            }
    except Exception:
        pass

    return {'state': 'NOT_RUNNING', 'percent_complete': 0}

# ============================================================================
# Original Functions (Database Operations)
# ============================================================================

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

def tail_dbtask_log(conn, task_id: str, follow: bool = True, poll=2.0, logger=None):
    """
    Tail RDS task log file with optional follow mode.
    Supports user cancellation with Ctrl+C.
    """
    log_name = f"dbtask-{task_id}.log"
    seen = 0

    try:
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
    except UserCancellation:
        if logger:
            logger.info("Log tailing cancelled by user")
        console.print("\n[yellow]Log tailing stopped[/yellow]")
        raise

def panel_ok(msg: str):
    console.print(Panel.fit(f"✅ {msg}", style="green"))

def panel_info(msg: str):
    console.print(Panel.fit(f"ℹ️  {msg}", style="blue"))

def panel_warn(msg: str):
    console.print(Panel.fit(f"⚠️  {msg}", style="yellow"))

def panel_err(msg: str):
    console.print(Panel.fit(f"❌ {msg}", style="red"))
