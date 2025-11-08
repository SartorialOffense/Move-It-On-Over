# TOML Configuration - Runtime Usage

## Specifying Config File at Runtime

### Command-Line Interface
All tools accept a `--config` parameter to specify the TOML file:

```bash
# Default: looks for config.toml in current directory
rdsdp-export start --schema MY_SCHEMA --job-name JOB1

# Specify custom config file
rdsdp-export --config /path/to/myconfig.toml start --schema MY_SCHEMA --job-name JOB1

# Use environment-specific configs
rdsdp-export --config configs/production.toml start --schema PROD_SCHEMA --job-name PROD_JOB
rdsdp-export --config configs/development.toml start --schema DEV_SCHEMA --job-name DEV_JOB

# Config file can be anywhere
rdsdp-export --config ~/migration-configs/customer1.toml start --schema CUST1 --job-name MIGRATE_CUST1
rdsdp-import --config ~/migration-configs/customer1.toml start --source-schema CUST1 --dest-schema CUST1_NEW
```

## Implementation Details

### Parser Setup (in each tool)
```python
# rdsdp_export.py
import argparse
from pathlib import Path
import os

def main():
    parser = argparse.ArgumentParser(description='RDS Data Pump Export')

    # Config file as top-level argument
    parser.add_argument(
        '--config',
        type=Path,
        default=Path('config.toml'),
        help='Path to TOML configuration file (default: config.toml)'
    )

    # Other global options that can override config
    parser.add_argument('--dsn', help='Override DSN from config')
    parser.add_argument('--user', help='Override user from config')
    parser.add_argument('--debug', action='store_true', help='Enable debug logging')

    # Subcommands
    subparsers = parser.add_subparsers(dest='command', required=True)

    # Start subcommand
    start_parser = subparsers.add_parser('start', help='Start export job')
    start_parser.add_argument('--schema', required=True)
    start_parser.add_argument('--job-name', required=True)
    start_parser.add_argument('--parallel', type=int, help='Override parallel from config')
    start_parser.add_argument('--bucket', help='Override S3 bucket from config')
    start_parser.add_argument('--follow', action='store_true', help='Monitor progress')

    args = parser.parse_args()

    # Load config from specified file
    config = {}
    if args.config.exists():
        config = load_config(args.config)
        print(f"✓ Loaded config from: {args.config}")
    else:
        print(f"⚠️ Config file not found: {args.config}, using defaults and CLI args")

    # Merge CLI overrides with config
    final_config = merge_config(config, args)

    # Execute command
    execute_command(args.command, final_config)
```

### Config Loading Function
```python
# rdsdp_common.py
import tomllib  # Python 3.11+
from pathlib import Path
import os

def load_config(config_path: Path) -> dict:
    """
    Load TOML configuration from specified path.

    Args:
        config_path: Path to TOML file

    Returns:
        Dictionary of configuration values
    """
    if not config_path.exists():
        return {}

    try:
        with open(config_path, 'rb') as f:
            config = tomllib.load(f)

        # Validate basic structure
        if 'database' not in config:
            print(f"⚠️ Warning: No [database] section in {config_path}")

        return config

    except tomllib.TOMLDecodeError as e:
        print(f"❌ Error parsing TOML file {config_path}: {e}")
        return {}

def merge_config(config: dict, args) -> dict:
    """
    Merge configuration with command-line overrides.
    CLI arguments take precedence over config file.

    Priority order (highest to lowest):
    1. CLI arguments
    2. Environment variables
    3. Config file
    4. Defaults
    """
    final = config.copy()

    # Database settings
    if not final.get('database'):
        final['database'] = {}

    # CLI overrides
    if hasattr(args, 'dsn') and args.dsn:
        final['database']['dsn'] = args.dsn
    if hasattr(args, 'user') and args.user:
        final['database']['user'] = args.user

    # Environment variable overrides
    if dsn := os.environ.get('ORACLE_DSN'):
        final['database'].setdefault('dsn', dsn)
    if user := os.environ.get('ORACLE_USER'):
        final['database'].setdefault('user', user)

    # Password always from environment
    final['database']['password'] = os.environ.get('ORACLE_PASSWORD')

    # Export/Import specific overrides
    if hasattr(args, 'parallel') and args.parallel:
        final.setdefault('export', {})['parallel'] = args.parallel
    if hasattr(args, 'bucket') and args.bucket:
        final.setdefault('export', {})['bucket'] = args.bucket

    return final
```

## Multiple Config Files Pattern

### Organize by Environment
```
configs/
├── base.toml          # Shared settings
├── development.toml   # Dev environment
├── staging.toml       # Staging environment
├── production.toml    # Production environment
└── customers/
    ├── customer1.toml
    ├── customer2.toml
    └── customer3.toml
```

### Example: base.toml
```toml
# Shared configuration
[export]
parallel = 4
compression = "ALL"
dpdir = "DATA_PUMP_DIR"

[import]
disable_constraints = true
post_rebuild = true
gather_stats = true

[logging]
level = "INFO"
```

### Example: production.toml
```toml
# Production-specific settings
[database]
dsn = "prod-oracle.company.com:1521/PRODDB"
user = "datapump_user"

[export]
parallel = 16  # More parallelism in prod
bucket = "prod-migrations"
s3_prefix = "exports/prod/"

[logging]
level = "WARNING"  # Less verbose in prod
```

### Example: customer1.toml
```toml
# Customer-specific migration
[database]
dsn = "customer1-db.region.rds.amazonaws.com:1521/ORCL"
user = "migration_user"

[export]
bucket = "customer1-migration"
s3_prefix = "2024-migration/"
# Custom tables to exclude
exclude_tables = ["TEMP_TABLE", "AUDIT_LOG"]

[import]
source_schema = "CUST1_PROD"
dest_schema = "CUST1_MIGRATED"
```

## Usage Examples

### Development Testing
```bash
# Quick test with dev config
rdsdp-export --config configs/development.toml start \
  --schema TEST_SCHEMA \
  --job-name TEST_001 \
  --follow
```

### Production Migration
```bash
# Production migration with specific config
rdsdp-export --config configs/production.toml start \
  --schema PROD_SCHEMA \
  --job-name PROD_MIGRATION_$(date +%Y%m%d) \
  --follow

# Can still override specific values
rdsdp-export --config configs/production.toml \
  --parallel 32 \  # Override parallel setting for this run
  start \
  --schema PROD_SCHEMA \
  --job-name URGENT_EXPORT
```

### Customer Migrations
```bash
# Loop through multiple customers
for customer in customer1 customer2 customer3; do
    rdsdp-export --config configs/customers/${customer}.toml start \
      --schema ${customer^^}_SCHEMA \
      --job-name ${customer}_migration \
      --follow
done
```

### Ad-hoc with Minimal Config
```bash
# Create temporary config for one-off migration
cat > /tmp/migration.toml << EOF
[database]
dsn = "temp-instance:1521/TEMPDB"
user = "admin"

[export]
bucket = "temp-migrations"
EOF

rdsdp-export --config /tmp/migration.toml start \
  --schema TEMP_SCHEMA \
  --job-name TEMP_JOB
```

## Error Handling

### Missing Config File
```python
def handle_missing_config(args):
    """Handle missing config file gracefully."""
    if not args.config.exists():
        # Check for common locations
        search_paths = [
            Path('config.toml'),
            Path('rdsdp.toml'),
            Path.home() / '.rdsdp' / 'config.toml',
            Path('/etc/rdsdp/config.toml'),
        ]

        for path in search_paths:
            if path.exists():
                print(f"ℹ️ Found config at: {path}")
                return load_config(path)

        # No config found - use CLI args only
        print(f"⚠️ No config file found. Using command-line arguments only.")

        # Must have minimum required args
        if not args.dsn or not args.user:
            print("❌ Error: --dsn and --user required when no config file exists")
            sys.exit(1)

        return {}
```

## Best Practices

### 1. Config File Naming
```bash
# Clear, descriptive names
rdsdp-export --config migration-prod-to-staging.toml start ...
rdsdp-export --config 2024-q1-archive.toml start ...
rdsdp-export --config customer-abc-initial.toml start ...
```

### 2. Version Control
```bash
# Keep configs in version control
git add configs/*.toml
git commit -m "Add production migration configs"
```

### 3. Template Configs
```bash
# Create template for new migrations
cp configs/template.toml configs/new-migration.toml
# Edit as needed
vim configs/new-migration.toml
```

### 4. Validation
```python
# rdsdp_common.py - Add config validation
def validate_config(config: dict) -> bool:
    """Validate configuration has required fields."""
    required = {
        'database': ['dsn', 'user'],
        'export': ['bucket'],
    }

    for section, fields in required.items():
        if section not in config:
            print(f"❌ Missing required section: [{section}]")
            return False
        for field in fields:
            if field not in config[section]:
                print(f"❌ Missing required field: {section}.{field}")
                return False

    return True
```

## Summary

The `--config` parameter provides complete flexibility:
- Specify any TOML file at runtime
- Organize configs by environment, customer, or purpose
- Override config values with CLI arguments
- Fall back to defaults when no config exists
- Mix and match configs for different scenarios

This gives you a clean separation between:
- **Configuration** (TOML files) - what environment/settings to use
- **Execution** (CLI args) - what specific operation to perform
- **Secrets** (env vars) - passwords never in files