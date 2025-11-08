# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

RDS Data Pump Tools - A suite of three Python 3.12 CLIs for Oracle RDS schema export/import via S3 with robust monitoring, cleanup, and table-level filtering.

**Core Components:**
- `rdsdp_export.py` - Export Oracle schema from RDS to S3
- `rdsdp_import.py` - Import schema from S3 into RDS
- `rdsdp_admin.py` - Administrative utilities (killall jobs, space reporting)
- `rdsdp_common.py` - Shared connection, RDS file utilities, and Rich output helpers

## Setup and Installation

```bash
# Create and activate virtual environment
uv venv
source .venv/bin/activate

# Install in editable mode
uv pip install -e .
```

**Requirements:**
- Python >= 3.12
- `python-oracledb` (thin mode)
- `rich` for terminal output
- RDS instance with IAM role permitting S3 read/write
- Database user with Data Pump and RDS admin package access

## Common Commands

### Export to S3
```bash
rdsdp-export \
  --dsn "host:1521/ORCLPDB1" \
  --user master \
  --password '***' \
  start \
  --schema SCHEMA_NAME \
  --job-name JOB_NAME \
  --dump-prefix export_prefix \
  --parallel 8 \
  --compression ALL \
  --upload-bucket bucket-name \
  --s3-prefix path/to/prefix/ \
  --follow-tasklog
```

### Import from S3
```bash
rdsdp-import \
  --dsn "host:1521/ORCLPDB1" \
  --user master \
  --password '***' \
  start \
  --job-name JOB_NAME \
  --dump-prefix export_prefix \
  --source-schema SOURCE_SCHEMA \
  --dest-schema DEST_SCHEMA \
  --download-bucket bucket-name \
  --s3-prefix path/to/prefix/ \
  --disable-constraints \
  --post-rebuild \
  --validate-constraints \
  --gather-stats \
  --follow-tasklog
```

### Admin Operations
```bash
# Show space usage by prefix
rdsdp-admin --dsn host:1521/DB --user master --password '***' space

# List files with filter
rdsdp-admin --dsn host:1521/DB --user master --password '***' ls --like prefix

# Stop all Data Pump jobs (use with caution)
rdsdp-admin --dsn host:1521/DB --user master --password '***' killall --immediate
```

### Dry-run Mode
Both export and import support `--dry-run` to preview operations without executing:
```bash
rdsdp-export ... start ... --dry-run
rdsdp-import ... start ... --dry-run
```

### Job Monitoring
```bash
# Check job status
rdsdp-export --dsn ... --user ... --password ... status --like JOB_PATTERN
rdsdp-import --dsn ... --user ... --password ... status --like JOB_PATTERN

# Stop a specific job
rdsdp-export --dsn ... --user ... --password ... stop --owner OWNER --job-name JOB_NAME [--immediate]
```

### Cleanup
```bash
# Preview cleanup (dry-run)
rdsdp-export --dsn ... --user ... --password ... cleanup --dpdir DATA_PUMP_DIR --prefix dump_prefix --dry-run

# Execute cleanup
rdsdp-export --dsn ... --user ... --password ... cleanup --dpdir DATA_PUMP_DIR --prefix dump_prefix
```

## Architecture

### Data Pump Integration
- Uses Oracle `DBMS_DATAPUMP` for schema-mode exports/imports
- Uses RDS-specific packages: `rdsadmin.rdsadmin_s3_tasks` (S3 transfers) and `rdsadmin.rds_file_util` (file operations)
- Export generates parallel dump pieces using `%U` file naming pattern
- Import auto-enumerates all dump pieces by prefix

### Table Filtering Strategy
**INCLUDE/EXCLUDE precedence:** Data Pump ANDs filters together. The tools apply INCLUDE filters first (restricting to specific tables), then EXCLUDE filters (subtracting tables).

- `--include-table TABLE_NAME` - Exact table name match
- `--include-like 'PATTERN%'` - SQL LIKE pattern
- `--exclude-table TABLE_NAME` - Exact exclusion
- `--exclude-like 'PATTERN%'` - SQL NOT LIKE pattern

### Metadata Control
**GRANTS/STATISTICS toggles:** Implemented via `EXCLUDE_PATH_EXPR` metadata filters
- `--grants include|exclude` - Control object grants (default: include)
- `--statistics include|exclude` - Control optimizer statistics (default: include)

### Import Constraint Handling
**Constraint disable/rebuild workflow:**
1. `--disable-constraints` - Sets `TRANSFORM:DISABLE_CONSTRAINTS:Y` during import for speed
2. `--post-rebuild` - After import completes:
   - Enable constraints with `NOVALIDATE` (fast)
   - Optionally `VALIDATE` constraints (expensive, requires `--validate-constraints`)
   - Rebuild `UNUSABLE` indexes (tries `ONLINE`, falls back to offline)
   - Optionally gather schema stats (requires `--gather-stats`)

### S3 Task Monitoring
- `--follow-tasklog` tails RDS task logs from `BDUMP/dbtask-<taskid>.log`
- Provides real-time feedback on S3 upload/download progress
- Uses `tail_dbtask_log()` from `rdsdp_common.py`

### Output & UX
- All tools use Rich library for formatted terminal output
- Consistent panel messaging: ✅ success, ℹ️ info, ⚠️ warnings, ❌ errors
- File listings show size in MB and modification times
- Tables use `MINIMAL_HEAVY_HEAD` box style for clean appearance

## Key Design Patterns

### Connection Management
All database operations use `python-oracledb` thin mode (no Oracle client required). Connection helper in `rdsdp_common.py:connect()` returns connection objects used throughout.

### PL/SQL Execution
- `run_plsql()` - Execute anonymous PL/SQL blocks with bind variables
- `one()` / `all_rows()` - Execute queries and fetch results
- All operations use bind variables to prevent SQL injection

### File Enumeration
Import auto-discovers dump files by:
1. Querying `rdsadmin.rds_file_util.listdir()` for `DATA_PUMP_DIR`
2. Filtering by `--dump-prefix` pattern
3. Selecting only `.dmp` files
4. Adding all matching files to import job

### Error Handling
- Operations commit after successful PL/SQL execution
- S3 task IDs returned via OUT bind variables
- Job stop/detach wrapped in exception handling for resilience

## Important Implementation Notes

### Parallelism
- Export: `--parallel N` sets degree of parallelism and creates N dump pieces via `%U`
- Import: Automatically processes all dump pieces in parallel based on source export settings

### Compression
Export supports: `ALL`, `DATA_ONLY`, `METADATA_ONLY`, `NONE` (default: `ALL`)

### Schema Remapping
Import uses `METADATA_REMAP` to map source schema to destination schema, enabling cross-schema imports.

### Default Values
- `--dpdir`: `DATA_PUMP_DIR` (Oracle directory object)
- `--dump-prefix`: `export_dump` (export), required (import)
- `--parallel`: 4 (export)
- `--compression`: `ALL` (export)
- `--log-filename`: `import.log` (import)

### Console Scripts
Defined in `pyproject.toml`:
- `rdsdp-export` → `rdsdp_export:main`
- `rdsdp-import` → `rdsdp_import:main`
- `rdsdp-admin` → `rdsdp_admin:main`
