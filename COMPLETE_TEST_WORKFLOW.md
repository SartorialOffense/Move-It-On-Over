# Complete Test Workflow - Pet Store Migration

This guide shows a complete end-to-end test of the RDS Data Pump tools using the Pet Store schema.

## Prerequisites

- Oracle RDS instance (or local Oracle DB)
- Python 3.9+
- AWS S3 bucket (for actual RDS, or skip S3 for local testing)

## Step 1: Install Tools

```bash
# Clone/navigate to rdsdp directory
cd /path/to/rdsdp

# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -e .
pip install faker  # For test data generation
```

## Step 2: Create Test Database Schema

```bash
# Connect to Oracle and create schema
sqlplus petstore_prod/password@//host:1521/ORCLPDB1 @create_petstore_schema.sql
```

Expected output:
```
Schema creation complete!
Run populate_petstore_data.py to load sample data
```

## Step 3: Populate with Test Data

```bash
# Generate realistic fake data
python populate_petstore_data.py host:1521/ORCLPDB1 petstore_prod password
```

Expected output:
```
Creating 500 customers...
Creating 200 products...
Creating 1000 orders...
Creating 150 rentals...
Creating 800 product reviews...
Creating 50 blog posts...
✅ Data population complete!
```

**Result:** 32 tables populated with ~3,000 rows of realistic test data

## Step 4: Configure Export

Create `petstore_export_config.toml`:

```toml
[database]
dsn = "prod-oracle.region.rds.amazonaws.com:1521/ORCLPDB1"
user = "petstore_prod"

[export]
parallel = 8
compression = "ALL"
bucket = "my-test-migrations"
s3_prefix = "petstore-test/"
dump_prefix = "petstore_prod"
```

Set password:
```bash
export ORACLE_PASSWORD='your_password'
```

## Step 5: Test Export (Excluding Audit Tables)

```bash
# Export production schema excluding 4 audit tables
rdsdp-export --config petstore_export_config.toml start \
  --schema PETSTORE_PROD \
  --job-name PETSTORE_EXPORT_TEST \
  --exclude-table PS_AUDIT_LOG \
  --exclude-table PS_TEMP_DATA \
  --exclude-table PS_SESSION_TRACKING \
  --exclude-table PS_ERROR_QUEUE \
  --follow
```

Expected output:
```
✓ Loaded config from: petstore_export_config.toml
═══════════════════════ Export Plan ═══════════════════════
Job: PETSTORE_EXPORT_TEST
Schema: PETSTORE_PROD
Parallel: 8
Compression: ALL
⚠️  EXCLUDE tables active

✅ Export job 'PETSTORE_EXPORT_TEST' started 🚀
ℹ️  S3 upload task started: 1234567890
⠋ Export: PETSTORE_EXPORT_TEST ━━━━━━━━━━━━━━ 100% 0:00:00
```

## Step 6: Verify Export

```bash
# Check job status
rdsdp-export --config petstore_export_config.toml status --like 'PETSTORE%'

# List dump files
rdsdp-admin --config petstore_export_config.toml ls --like 'petstore_prod%'

# Check logs
tail -20 logs/rdsdp_export_*.log
```

## Step 7: Configure Import

Create `petstore_import_config.toml`:

```toml
[database]
dsn = "dev-oracle.region.rds.amazonaws.com:1521/ORCLPDB1"
user = "petstore_dev"

[import]
parallel = 8
disable_constraints = true
post_rebuild = true
validate_constraints = false
gather_stats = true
bucket = "my-test-migrations"
s3_prefix = "petstore-test/"
```

## Step 8: Test Import (with Schema Rename)

```bash
# Import to dev schema with renamed schema
export ORACLE_PASSWORD='dev_password'

rdsdp-import --config petstore_import_config.toml start \
  --source-schema PETSTORE_PROD \
  --dest-schema PETSTORE_DEV \
  --job-name PETSTORE_IMPORT_TEST \
  --dump-prefix petstore_prod \
  --exclude-table PS_AUDIT_LOG \
  --exclude-table PS_TEMP_DATA \
  --exclude-table PS_SESSION_TRACKING \
  --exclude-table PS_ERROR_QUEUE \
  --disable-constraints \
  --post-rebuild \
  --gather-stats \
  --follow
```

Expected output:
```
✓ Loaded config from: petstore_import_config.toml
ℹ️  S3 download task started: 9876543210
✅ Import job 'PETSTORE_IMPORT_TEST' started 🚀
⠋ Import: PETSTORE_IMPORT_TEST ━━━━━━━━━━━━━━ 100% 0:00:00
✅ Post-rebuild complete: constraints enabled, indexes rebuilt
✅ Statistics gathered for PETSTORE_DEV
```

## Step 9: Verify Import Results

```sql
-- Connect to dev database
sqlplus petstore_dev/password@//dev-host:1521/ORCLPDB1

-- Check table counts
SELECT table_name, num_rows
FROM user_tables
WHERE table_name LIKE 'PS_%'
  AND table_name NOT IN ('PS_AUDIT_LOG', 'PS_TEMP_DATA', 'PS_SESSION_TRACKING', 'PS_ERROR_QUEUE')
ORDER BY table_name;

-- Verify 28 tables imported (32 - 4 excluded)

-- Check customer count
SELECT COUNT(*) FROM ps_customers;
-- Expected: 500

-- Check order count
SELECT COUNT(*) FROM ps_orders;
-- Expected: 1000

-- Check rental count
SELECT COUNT(*) FROM ps_rentals;
-- Expected: 150

-- Verify schema rename worked
SELECT DISTINCT owner FROM all_tables WHERE table_name LIKE 'PS_%';
-- Expected: PETSTORE_DEV (not PETSTORE_PROD)

-- Check constraints are enabled
SELECT constraint_name, status, validated
FROM user_constraints
WHERE table_name LIKE 'PS_%'
  AND constraint_type = 'R';
-- Expected: All should be ENABLED, VALIDATED (or NOT VALIDATED if --validate-constraints skipped)

-- Check indexes are valid
SELECT index_name, status
FROM user_indexes
WHERE table_name LIKE 'PS_%';
-- Expected: All should be VALID
```

## Step 10: Test Queries on Imported Data

```sql
-- Top customers by order value
SELECT * FROM ps_customer_summary
WHERE total_orders > 5
ORDER BY lifetime_value DESC
FETCH FIRST 10 ROWS ONLY;

-- Inventory needing reorder
SELECT product_code, product_name, quantity_available, reorder_point
FROM ps_inventory_status
WHERE needs_reorder = 'Y';

-- Upcoming rental events
SELECT rental_number, customer_id, event_date, event_type, rental_status
FROM ps_rentals
WHERE event_date BETWEEN SYSDATE AND SYSDATE + 30
ORDER BY event_date;

-- Top rated products
SELECT p.product_name, COUNT(r.review_id) as reviews, ROUND(AVG(r.rating), 2) as avg_rating
FROM ps_products p
JOIN ps_product_reviews r ON p.product_id = r.product_id
GROUP BY p.product_name
HAVING COUNT(r.review_id) >= 5
ORDER BY avg_rating DESC, reviews DESC
FETCH FIRST 10 ROWS ONLY;
```

## Step 11: Test Cleanup

```bash
# Preview cleanup (dry-run first!)
rdsdp-export --config petstore_export_config.toml cleanup \
  --prefix petstore_prod \
  --dry-run

# Actually cleanup
rdsdp-export --config petstore_export_config.toml cleanup \
  --prefix petstore_prod
```

## Performance Expectations

### Export Performance
- **Small dataset** (500 customers, 1000 orders): 30-60 seconds
- **With S3 upload**: Add 1-2 minutes
- **Parallel 8**: Should create 8 dump pieces

### Import Performance
- **Without constraints**: 30-60 seconds
- **Post-rebuild (enable constraints, rebuild indexes)**: Add 30-60 seconds
- **Gather stats**: Add 10-30 seconds
- **Total**: 2-3 minutes end-to-end

## Success Criteria

✅ All 28 tables imported (4 excluded)
✅ Row counts match source
✅ Schema renamed correctly (PETSTORE_DEV, not PETSTORE_PROD)
✅ All foreign keys enabled and validated
✅ All indexes rebuilt and valid
✅ Statistics up to date
✅ Queries run successfully
✅ No orphaned dump files

## Troubleshooting

### Export Fails

Check logs:
```bash
tail -50 logs/rdsdp_export_*.log
```

Common issues:
- Insufficient Data Pump directory space
- S3 IAM permissions
- Network connectivity

### Import Fails

Check logs:
```bash
tail -50 logs/rdsdp_import_*.log
```

Common issues:
- Tablespace insufficient space
- Destination schema doesn't exist
- Name conflicts (drop dest schema first)

### Jobs Stuck

Check job status:
```bash
rdsdp-export --config config.toml status
```

Stop if needed:
```bash
rdsdp-export --config config.toml stop \
  --owner PETSTORE_PROD \
  --job-name PETSTORE_EXPORT_TEST \
  --immediate
```

## Automated Testing Script

Create `test_migration.sh`:

```bash
#!/bin/bash
set -e

export ORACLE_PASSWORD='password'

echo "1. Creating schema..."
sqlplus petstore_prod/password@//host:1521/ORCLPDB1 @create_petstore_schema.sql

echo "2. Populating data..."
python populate_petstore_data.py host:1521/ORCLPDB1 petstore_prod password

echo "3. Exporting..."
rdsdp-export --config petstore_export_config.toml start \
  --schema PETSTORE_PROD \
  --job-name AUTO_TEST_EXPORT \
  --exclude-table PS_AUDIT_LOG \
  --exclude-table PS_TEMP_DATA \
  --exclude-table PS_SESSION_TRACKING \
  --exclude-table PS_ERROR_QUEUE \
  --follow

echo "4. Importing..."
rdsdp-import --config petstore_import_config.toml start \
  --source-schema PETSTORE_PROD \
  --dest-schema PETSTORE_DEV \
  --job-name AUTO_TEST_IMPORT \
  --dump-prefix petstore_prod \
  --exclude-table PS_AUDIT_LOG \
  --exclude-table PS_TEMP_DATA \
  --exclude-table PS_SESSION_TRACKING \
  --exclude-table PS_ERROR_QUEUE \
  --disable-constraints \
  --post-rebuild \
  --gather-stats \
  --follow

echo "5. Verifying..."
sqlplus -S petstore_dev/password@//dev-host:1521/ORCLPDB1 << EOF
SET PAGESIZE 0 FEEDBACK OFF VERIFY OFF HEADING OFF ECHO OFF
SELECT COUNT(*) FROM ps_customers;
EXIT;
EOF

echo "✅ Test complete!"
```

Make executable:
```bash
chmod +x test_migration.sh
./test_migration.sh
```

## Next Steps

After successful testing:

1. **Document your findings** - Note performance, any issues
2. **Adjust parallelism** - Test with different `--parallel` values
3. **Test large datasets** - Increase row counts in populate script
4. **Test failure scenarios** - Kill jobs, test resume
5. **Production deployment** - Use tested configs for real migrations
