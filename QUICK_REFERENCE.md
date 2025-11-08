# RDS Data Pump Tools - Quick Reference

## Common Scenarios

### Export with Table Exclusions

Export a schema excluding specific tables:

```bash
export ORACLE_PASSWORD='password'

rdsdp-export --config config_export_example.toml start \
  --schema PROD_SCHEMA \
  --job-name EXPORT_$(date +%Y%m%d) \
  --exclude-table AUDIT_LOG \
  --exclude-table TEMP_DATA \
  --exclude-table SESSION_TRACKING \
  --exclude-table ERROR_QUEUE \
  --follow
```

### Import with Schema Rename

Import and rename schema from PROD_SCHEMA to DEV_SCHEMA:

```bash
export ORACLE_PASSWORD='password'

rdsdp-import --config config_import_example.toml start \
  --source-schema PROD_SCHEMA \
  --dest-schema DEV_SCHEMA \
  --job-name IMPORT_$(date +%Y%m%d) \
  --dump-prefix prod_export \
  --exclude-table AUDIT_LOG \
  --exclude-table TEMP_DATA \
  --exclude-table SESSION_TRACKING \
  --exclude-table ERROR_QUEUE \
  --disable-constraints \
  --post-rebuild \
  --gather-stats \
  --follow
```

## Table Filtering Options

### Exact Table Names
```bash
--exclude-table AUDIT_LOG \
--exclude-table TEMP_DATA \
--exclude-table SESSION_TRACKING \
--exclude-table ERROR_QUEUE
```

### Pattern Matching
```bash
# Exclude all tables starting with TEMP_
--exclude-like 'TEMP_%'

# Exclude all audit tables
--exclude-like '%_AUDIT'

# Include only customer tables
--include-like 'CUSTOMER_%'
```

### Multiple Patterns
```bash
--exclude-like 'TEMP_%' \
--exclude-like '%_AUDIT' \
--exclude-like 'OLD_%' \
--exclude-table MIGRATION_LOG
```

## Configuration Files

### Export Configuration (`config_export_example.toml`)

```toml
[database]
dsn = "prod-host:1521/ORCLPDB1"
user = "datapump_user"

[export]
parallel = 8
compression = "ALL"
bucket = "my-oracle-migrations"
s3_prefix = "exports/production/2025-01/"
dump_prefix = "prod_export"
```

### Import Configuration (`config_import_example.toml`)

```toml
[database]
dsn = "dev-host:1521/ORCLPDB1"
user = "datapump_user"

[import]
parallel = 8
disable_constraints = true
post_rebuild = true
gather_stats = true
bucket = "my-oracle-migrations"
s3_prefix = "exports/production/2025-01/"
```

## Complete Workflow

```bash
#!/bin/bash
export ORACLE_PASSWORD='password'

# 1. Export from PROD_SCHEMA (exclude 4 tables)
rdsdp-export --config config_export_example.toml start \
  --schema PROD_SCHEMA \
  --job-name PROD_TO_DEV_EXPORT \
  --exclude-table AUDIT_LOG \
  --exclude-table TEMP_DATA \
  --exclude-table SESSION_TRACKING \
  --exclude-table ERROR_QUEUE \
  --follow

# 2. Import to DEV_SCHEMA (schema rename + same exclusions)
rdsdp-import --config config_import_example.toml start \
  --source-schema PROD_SCHEMA \
  --dest-schema DEV_SCHEMA \
  --job-name PROD_TO_DEV_IMPORT \
  --dump-prefix prod_export \
  --exclude-table AUDIT_LOG \
  --exclude-table TEMP_DATA \
  --exclude-table SESSION_TRACKING \
  --exclude-table ERROR_QUEUE \
  --disable-constraints \
  --post-rebuild \
  --gather-stats \
  --follow

# 3. Verify
rdsdp-import --config config_import_example.toml status
```

## Monitoring & Management

### Check Job Status
```bash
rdsdp-export --config config.toml status
rdsdp-export --config config.toml status --like 'EXPORT_%'
```

### Stop a Job
```bash
rdsdp-export --config config.toml stop \
  --owner DATAPUMP_USER \
  --job-name EXPORT_20250107
```

### Cleanup Old Dumps
```bash
# Preview what will be deleted
rdsdp-export --config config.toml cleanup \
  --prefix old_export \
  --dry-run

# Actually delete
rdsdp-export --config config.toml cleanup \
  --prefix old_export
```

### Follow S3 Upload Progress
```bash
rdsdp-export --config config.toml start \
  --schema MY_SCHEMA \
  --job-name MY_JOB \
  --follow-tasklog  # Tails S3 task log
```

## Import Options Explained

### Basic Import (Fast but No Constraints)
```bash
--disable-constraints  # Import without constraints
```

### Full Import with Rebuild (Slower but Complete)
```bash
--disable-constraints \  # Import fast
--post-rebuild \         # Rebuild constraints/indexes after
--validate-constraints \ # Validate data integrity (slow)
--gather-stats          # Update optimizer statistics
```

### Quick Import for Testing (No Post-Processing)
```bash
# No flags - imports with all constraints enabled
# Slower but validates during import
```

## Environment Variables

```bash
# Required
export ORACLE_PASSWORD='your_password'

# Optional (override config)
export ORACLE_DSN='host:1521/DB'
export ORACLE_USER='datapump_user'
```

## Logs

Logs are automatically created in `./logs/`:
```
logs/
├── rdsdp_export_20250107_143022.log
├── rdsdp_import_20250107_150145.log
└── rdsdp_admin_20250107_152301.log
```

## Dry Run

Test commands without executing:
```bash
rdsdp-export --config config.toml start \
  --schema MY_SCHEMA \
  --job-name TEST_JOB \
  --dry-run  # Shows what would be executed
```

## Common Patterns

### Export Large Schema (High Parallelism)
```bash
rdsdp-export --config config.toml start \
  --schema LARGE_SCHEMA \
  --job-name LARGE_EXPORT \
  --parallel 16 \
  --compression ALL \
  --follow
```

### Import to Staging (Quick, No Validation)
```bash
rdsdp-import --config config.toml start \
  --source-schema PROD_SCHEMA \
  --dest-schema STAGING_SCHEMA \
  --job-name STAGING_IMPORT \
  --dump-prefix prod_export \
  --disable-constraints \
  --post-rebuild \
  --follow
```

### Copy Schema Within Same Database
```bash
# Export
rdsdp-export --config config.toml start \
  --schema SOURCE_SCHEMA \
  --job-name COPY_EXPORT

# Import (no S3, files stay in DATA_PUMP_DIR)
rdsdp-import --config config.toml start \
  --source-schema SOURCE_SCHEMA \
  --dest-schema TARGET_SCHEMA \
  --job-name COPY_IMPORT \
  --dump-prefix copy_export
```

## Progress Monitoring

When using `--follow`:
```
⠋ Export: PROD_EXPORT_20250107 ━━━━━━━━━━━━━━━━━━━━ 47% 0:02:15
```

Press `Ctrl+C` to stop monitoring (job continues running in database).

## Troubleshooting

### View Recent Jobs
```bash
rdsdp-export --config config.toml status
```

### Check Disk Space
```bash
rdsdp-admin --config config.toml space
```

### List Dump Files
```bash
rdsdp-admin --config config.toml ls --like 'export%'
```

### View Log Files
```bash
ls -lh logs/
tail -f logs/rdsdp_export_*.log
```
