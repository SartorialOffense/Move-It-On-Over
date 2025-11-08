# RDS Data Pump Tools

Simple CLI tools for Oracle RDS data migration via S3.

## Features

- ✅ Export Oracle schemas to S3 via Data Pump
- ✅ Import schemas from S3 with schema remapping
- ✅ TOML configuration file support
- ✅ Simple file logging
- ✅ Automatic retry for S3 operations
- ✅ Progress monitoring with Rich progress bars
- ✅ Graceful Ctrl+C handling

## Installation

```bash
# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install in editable mode
pip install -e .
```

## Configuration

Create `config.toml` from the example:

```bash
cp config.toml.example config.toml
# Edit config.toml with your settings
```

Example configuration:

```toml
[database]
dsn = "your-host.region.rds.amazonaws.com:1521/ORCLPDB1"
user = "master"
# password from ORACLE_PASSWORD env var

[export]
parallel = 8
bucket = "your-bucket"
s3_prefix = "exports/"

[import]
parallel = 8
disable_constraints = true
post_rebuild = true
```

Set your database password:

```bash
export ORACLE_PASSWORD='your_password'
```

## Usage

### Export Schema to S3

```bash
# Using config file
rdsdp-export --config config.toml start \
  --schema MY_SCHEMA \
  --job-name EXPORT_JOB \
  --follow

# Override config settings
rdsdp-export --config config.toml start \
  --schema MY_SCHEMA \
  --job-name EXPORT_JOB \
  --parallel 16 \
  --upload-bucket custom-bucket \
  --follow

# With table filtering
rdsdp-export --config config.toml start \
  --schema MY_SCHEMA \
  --job-name EXPORT_JOB \
  --include-like 'CUSTOMER%' \
  --exclude-table 'TEMP_TABLE' \
  --follow
```

### Import Schema from S3

```bash
# Basic import
rdsdp-import --config config.toml start \
  --source-schema OLD_SCHEMA \
  --dest-schema NEW_SCHEMA \
  --job-name IMPORT_JOB \
  --dump-prefix export_dump \
  --follow

# With post-import rebuild
rdsdp-import --config config.toml start \
  --source-schema OLD_SCHEMA \
  --dest-schema NEW_SCHEMA \
  --job-name IMPORT_JOB \
  --dump-prefix export_dump \
  --disable-constraints \
  --post-rebuild \
  --gather-stats \
  --follow
```

### Check Job Status

```bash
rdsdp-export --config config.toml status --like 'EXPORT%'
rdsdp-import --config config.toml status --like 'IMPORT%'
```

### Administrative Tasks

```bash
# Show space usage
rdsdp-admin --config config.toml space

# List files with pattern
rdsdp-admin --config config.toml ls --like 'export%'

# Clean up old dumps (dry-run first!)
rdsdp-export --config config.toml cleanup --prefix old_export --dry-run
rdsdp-export --config config.toml cleanup --prefix old_export
```

## Logging

Logs are automatically created in the `logs/` directory with timestamps:

- `rdsdp_export_YYYYMMDD_HHMMSS.log`
- `rdsdp_import_YYYYMMDD_HHMMSS.log`
- `rdsdp_admin_YYYYMMDD_HHMMSS.log`

## Configuration Priority

Settings are merged in this order (highest to lowest priority):

1. **CLI arguments** - `--dsn host:1521/DB`
2. **Environment variables** - `ORACLE_PASSWORD`, `ORACLE_DSN`, `ORACLE_USER`
3. **Config file** - `config.toml`
4. **Built-in defaults**

## Progress Monitoring

Use `--follow` to monitor Data Pump job progress with a live progress bar:

```bash
rdsdp-export --config config.toml start \
  --schema MY_SCHEMA \
  --job-name EXPORT_JOB \
  --follow
```

The progress bar shows:
- Job name and operation
- Percentage complete
- Estimated time remaining
- Current status

Press Ctrl+C to stop monitoring (job continues running).

## Retry Logic

S3 operations automatically retry up to 3 times with exponential backoff:
- First retry: 5 seconds
- Second retry: 10 seconds
- Third retry: 20 seconds

This handles transient network issues automatically.

## Requirements

- Python >= 3.9
- Oracle RDS instance with Data Pump enabled
- IAM role with S3 read/write permissions
- Database user with Data Pump and RDS admin package access

## Project Structure

```
rdsdp/
├── rdsdp_common.py      # Shared utilities
├── rdsdp_export.py      # Export tool
├── rdsdp_import.py      # Import tool
├── rdsdp_admin.py       # Admin utilities
├── pyproject.toml       # Project metadata
├── config.toml.example  # Config template
└── logs/                # Log files (created automatically)
```

## Development

```bash
# Install in development mode
pip install -e .

# Run tests
pytest tests/

# Check code
python3 -m py_compile rdsdp_*.py
```

## License

MIT

## Support

For issues or questions, please file an issue on the project repository.
