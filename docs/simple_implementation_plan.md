# RDS Data Pump Tools - Simplified Implementation Plan

## Goal
Build a practical CLI tool for Oracle RDS data migration via S3. Focus on reliability and ease of use, not enterprise features.

## Timeline: 1-2 Weeks

## Phase 1: Get It Working (Days 1-2)

### Extract and Organize Code
```bash
# Simple extraction script
python extract_code.py  # Pull code from starting_point.md

# Basic structure
rdsdp/
├── rdsdp_common.py
├── rdsdp_export.py
├── rdsdp_import.py
├── rdsdp_admin.py
├── config.toml        # Simple config file
└── pyproject.toml
```

### Basic Dependencies
```toml
# pyproject.toml
[project]
name = "rdsdp"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "python-oracledb>=2.0.0",
    "rich>=13.7.0",
    "tomli>=2.0.0; python_version < '3.11'",
    "tomllib; python_version >= '3.11'",
]

[project.scripts]
rdsdp-export = "rdsdp_export:main"
rdsdp-import = "rdsdp_import:main"
rdsdp-admin = "rdsdp_admin:main"
```

## Phase 2: Core Improvements (Days 3-5)

### 1. Simple File Logging
```python
# rdsdp_common.py - Add basic logging
import logging
from datetime import datetime

def setup_logging(operation: str):
    """Simple file logging setup."""
    log_file = f"rdsdp_{operation}_{datetime.now():%Y%m%d_%H%M%S}.log"

    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler()  # Keep console output too
        ]
    )
    return logging.getLogger(__name__)

# Use in each tool
logger = setup_logging('export')
logger.info(f"Starting export job: {job_name}")
```

### 2. TOML Configuration Support
```python
# rdsdp_common.py - Add config loading
import tomllib  # Python 3.11+
from pathlib import Path
import os

def load_config(config_file: Path = Path("config.toml")):
    """Load configuration from TOML file."""
    config = {}

    if config_file.exists():
        with open(config_file, 'rb') as f:
            config = tomllib.load(f)

    # Override with environment variables
    if dsn := os.environ.get('ORACLE_DSN'):
        config.setdefault('database', {})['dsn'] = dsn
    if user := os.environ.get('ORACLE_USER'):
        config.setdefault('database', {})['user'] = user

    return config

# Sample config.toml
"""
[database]
dsn = "host:1521/ORCLPDB1"
user = "master"
# Password from ORACLE_PASSWORD env var

[export]
parallel = 8
compression = "ALL"
dpdir = "DATA_PUMP_DIR"
bucket = "my-bucket"
s3_prefix = "exports/"

[import]
parallel = 8
disable_constraints = true
post_rebuild = true
gather_stats = true
"""
```

### 3. Simple Retry Logic for S3
```python
# rdsdp_common.py - Add basic retry
import time
from functools import wraps

def retry_on_failure(max_attempts=3, delay=5):
    """Simple retry decorator for S3 operations."""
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
                        logger.warning(f"Attempt {attempt + 1} failed: {e}. Retrying in {wait_time}s...")
                        time.sleep(wait_time)
                    else:
                        logger.error(f"All {max_attempts} attempts failed")
            raise last_error
        return wrapper
    return decorator

# Use for S3 operations
@retry_on_failure(max_attempts=3, delay=5)
def upload_to_s3(conn, bucket: str, prefix: str, dpdir: str):
    """Upload with automatic retry."""
    # ... existing upload code ...
```

### 4. Progress Indicators
```python
# rdsdp_common.py - Add progress monitoring
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeRemainingColumn
from rich.live import Live
from rich.table import Table

def monitor_job_progress(conn, job_name: str, operation: str):
    """Simple progress monitoring using Rich."""
    with Progress(
        SpinnerColumn(),
        TextColumn("[bold blue]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeRemainingColumn(),
    ) as progress:

        task = progress.add_task(f"{operation}: {job_name}", total=100)

        while True:
            # Query job status
            status = get_job_status(conn, job_name)

            if status['state'] == 'EXECUTING':
                # Update progress if we have percentage
                if pct := status.get('percent_complete'):
                    progress.update(task, completed=pct)
            elif status['state'] in ('COMPLETED', 'STOPPED'):
                progress.update(task, completed=100)
                break

            time.sleep(2)

def get_job_status(conn, job_name: str) -> dict:
    """Get Data Pump job status."""
    sql = """
    SELECT state, job_mode,
           ROUND((sofar/totalwork) * 100, 2) as percent_complete
    FROM dba_datapump_jobs j
    LEFT JOIN v$session_longops l ON l.opname = j.job_name
    WHERE j.job_name = :job_name
    """
    with conn.cursor() as cur:
        cur.execute(sql, {'job_name': job_name})
        row = cur.fetchone()
        if row:
            return {
                'state': row[0],
                'mode': row[1],
                'percent_complete': row[2] or 0
            }
    return {'state': 'UNKNOWN', 'percent_complete': 0}
```

### 5. User Cancellation
```python
# rdsdp_common.py - Handle Ctrl+C gracefully
import signal
import sys

def setup_signal_handlers():
    """Setup Ctrl+C handler."""
    def signal_handler(sig, frame):
        print("\n\n⚠️  Interrupted by user. Cleaning up...")
        # Cleanup code here if needed
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)

# Call at start of main()
setup_signal_handlers()
```

## Phase 3: Integration (Days 6-7)

### Update Main Scripts
```python
# rdsdp_export.py - Integrated improvements
import argparse
from pathlib import Path
from rdsdp_common import (
    connect, setup_logging, load_config,
    retry_on_failure, monitor_job_progress,
    setup_signal_handlers
)

def main():
    setup_signal_handlers()

    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, default=Path('config.toml'))
    parser.add_argument('--dsn', help='Override DSN from config')
    parser.add_argument('--user', help='Override user from config')
    # ... other args ...

    subparsers = parser.add_subparsers(dest='command')

    # Start command
    start_parser = subparsers.add_parser('start')
    start_parser.add_argument('--schema', required=True)
    start_parser.add_argument('--job-name', required=True)
    start_parser.add_argument('--follow', action='store_true',
                            help='Monitor progress')

    args = parser.parse_args()

    # Load config and merge with CLI args
    config = load_config(args.config)

    # Use CLI args to override config
    dsn = args.dsn or config.get('database', {}).get('dsn')
    user = args.user or config.get('database', {}).get('user')
    password = os.environ['ORACLE_PASSWORD']

    # Setup logging
    logger = setup_logging('export')
    logger.info(f"Starting export with config from {args.config}")

    # Connect
    conn = connect(dsn, user, password)

    if args.command == 'start':
        start_export(conn, args, config, logger)

        if args.follow:
            monitor_job_progress(conn, args.job_name, 'Export')

def start_export(conn, args, config, logger):
    """Start export with retry logic."""

    @retry_on_failure(max_attempts=3)
    def do_export():
        # Original export code here
        logger.info(f"Starting export job {args.job_name}")
        # ... DBMS_DATAPUMP calls ...

    do_export()

    # S3 upload with retry
    @retry_on_failure(max_attempts=3, delay=10)
    def do_upload():
        logger.info("Starting S3 upload")
        upload_to_s3(
            conn,
            config['export'].get('bucket'),
            config['export'].get('s3_prefix'),
            config['export'].get('dpdir', 'DATA_PUMP_DIR')
        )

    if config['export'].get('bucket'):
        do_upload()
```

## Phase 4: Testing (Days 8-9)

### Basic Test Suite
```python
# test_rdsdp.py
import pytest
from unittest.mock import Mock, patch
import tomllib

def test_config_loading():
    """Test TOML config loading."""
    config_content = """
    [database]
    dsn = "test:1521/TEST"
    user = "testuser"
    """

    with patch('builtins.open', mock_open(read_data=config_content)):
        config = load_config(Path('test.toml'))

    assert config['database']['dsn'] == "test:1521/TEST"
    assert config['database']['user'] == "testuser"

def test_retry_logic():
    """Test retry on failure."""
    mock_func = Mock(side_effect=[Exception("Fail"), Exception("Fail"), "Success"])

    @retry_on_failure(max_attempts=3, delay=0.1)
    def failing_func():
        return mock_func()

    result = failing_func()
    assert result == "Success"
    assert mock_func.call_count == 3

@patch('oracledb.connect')
def test_connection(mock_connect):
    """Test database connection."""
    mock_conn = Mock()
    mock_connect.return_value = mock_conn

    conn = connect('host:1521/DB', 'user', 'pass')

    assert conn == mock_conn
    mock_connect.assert_called_once()
```

## Phase 5: Documentation (Day 10)

### Simple README.md
```markdown
# RDS Data Pump Tools

Simple CLI tools for Oracle RDS data migration via S3.

## Installation

```bash
pip install -e .
```

## Configuration

Create `config.toml`:

```toml
[database]
dsn = "your-host:1521/ORCLPDB1"
user = "master"

[export]
parallel = 8
bucket = "your-bucket"
s3_prefix = "exports/"

[import]
parallel = 8
```

Set password:
```bash
export ORACLE_PASSWORD=your_password
```

## Usage

### Export
```bash
rdsdp-export --config config.toml start \
  --schema MY_SCHEMA \
  --job-name EXPORT_JOB \
  --follow
```

### Import
```bash
rdsdp-import --config config.toml start \
  --source-schema OLD_SCHEMA \
  --dest-schema NEW_SCHEMA \
  --job-name IMPORT_JOB \
  --follow
```

### Check Status
```bash
rdsdp-export status --like 'EXPORT%'
```

### Admin
```bash
# Show space usage
rdsdp-admin space

# Clean up old files
rdsdp-admin cleanup --prefix old_export --dry-run
```

## Logging

Logs are automatically created:
- `rdsdp_export_YYYYMMDD_HHMMSS.log`
- `rdsdp_import_YYYYMMDD_HHMMSS.log`

## Features

- ✅ Simple TOML configuration
- ✅ Automatic retry for S3 operations
- ✅ Progress monitoring
- ✅ File logging
- ✅ Ctrl+C handling
```

## What We're NOT Building

- ❌ Prometheus metrics
- ❌ Grafana dashboards
- ❌ Complex audit trails
- ❌ Docker containers
- ❌ CI/CD pipelines
- ❌ API endpoints
- ❌ Web interfaces
- ❌ Database connection pooling
- ❌ Distributed tracing

## What We ARE Building

- ✅ **Reliable CLI tool** that gets the job done
- ✅ **Simple config file** (TOML) to avoid long command lines
- ✅ **Basic retry logic** for S3 (because networks fail)
- ✅ **Progress indicators** so you know it's working
- ✅ **Log files** for debugging when things go wrong
- ✅ **Clean Ctrl+C handling** to stop gracefully

## Deliverables

1. **Working Python scripts** extracted from markdown
2. **TOML config support** for common settings
3. **Simple logging** to files
4. **Basic retry** for S3 operations
5. **Progress bars** using Rich
6. **Basic tests** for critical functions
7. **Simple README** with examples

## Total Effort: ~40 hours (1-2 weeks)

This is a practical tool for data migration, not an enterprise monitoring solution.