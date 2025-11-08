#!/bin/bash
# Example: Export PROD_SCHEMA and import as DEV_SCHEMA
# Excludes 4 tables: AUDIT_LOG, TEMP_DATA, SESSION_TRACKING, ERROR_QUEUE

set -e  # Exit on error

# Set database password
export ORACLE_PASSWORD='your_secure_password_here'

echo "================================================================"
echo "Oracle RDS Migration Example"
echo "Source: PROD_SCHEMA (production)"
echo "Target: DEV_SCHEMA (development)"
echo "Excluded tables: AUDIT_LOG, TEMP_DATA, SESSION_TRACKING, ERROR_QUEUE"
echo "================================================================"
echo

# Step 1: Export from production
echo "Step 1: Exporting PROD_SCHEMA from production database..."
rdsdp-export --config config_export_example.toml start \
  --schema PROD_SCHEMA \
  --job-name PROD_EXPORT_$(date +%Y%m%d_%H%M%S) \
  --exclude-table AUDIT_LOG \
  --exclude-table TEMP_DATA \
  --exclude-table SESSION_TRACKING \
  --exclude-table ERROR_QUEUE \
  --follow

echo
echo "✅ Export complete!"
echo

# Step 2: Check export status
echo "Step 2: Checking export job status..."
rdsdp-export --config config_export_example.toml status --like 'PROD_EXPORT%'

echo
echo "Press Enter to continue with import..."
read

# Step 3: Import to development (with schema rename)
echo "Step 3: Importing to development as DEV_SCHEMA..."
rdsdp-import --config config_import_example.toml start \
  --source-schema PROD_SCHEMA \
  --dest-schema DEV_SCHEMA \
  --job-name DEV_IMPORT_$(date +%Y%m%d_%H%M%S) \
  --dump-prefix prod_export \
  --exclude-table AUDIT_LOG \
  --exclude-table TEMP_DATA \
  --exclude-table SESSION_TRACKING \
  --exclude-table ERROR_QUEUE \
  --disable-constraints \
  --post-rebuild \
  --gather-stats \
  --follow

echo
echo "✅ Import complete!"
echo

# Step 4: Check import status
echo "Step 4: Checking import job status..."
rdsdp-import --config config_import_example.toml status --like 'DEV_IMPORT%'

echo
echo "================================================================"
echo "Migration Complete!"
echo "================================================================"
echo
echo "Next steps:"
echo "1. Verify data in DEV_SCHEMA"
echo "2. Clean up old dump files if needed:"
echo "   rdsdp-export --config config_export_example.toml cleanup --prefix prod_export --dry-run"
echo "3. Check logs in ./logs/ directory for details"
