# Pet Store & Tuxedo Rental Database Schema

## Overview

A comprehensive Oracle database schema for a business that sells pet supplies **and** rents formal tuxedos. This dual-purpose business model provides a rich, realistic dataset for testing Oracle Data Pump export/import operations.

## Business Features

### Pet Store
- Pet food, toys, accessories, and health products
- Full product catalog with categories
- Inventory management across multiple warehouses
- Customer tracking and loyalty programs
- Product reviews and ratings

### Tuxedo Rental Service
- Formal tuxedo rental for weddings, proms, galas
- Rental tracking with event dates
- Deposit and late fee management
- Condition tracking (out/in)
- Damage fee assessment

### Shared Services
- Customer management (shared between retail and rental)
- Accounts Payable (vendor invoices, purchase orders)
- Accounts Receivable (customer invoices, payments)
- Blog with posts and comments
- Comprehensive reporting views

## Database Statistics

When fully populated:
- **500 customers** with complete contact information
- **200 products** (160 pet supplies, 40 tuxedo items)
- **1,000 sales orders** with multiple line items
- **150 tuxedo rentals** with event tracking
- **800 product reviews** from customers
- **50 blog posts** with 300+ comments
- **25 vendors** with purchase orders
- **3 warehouses** with inventory tracking

## Schema Overview

### Customer & Sales (11 tables)
- `ps_customers` - Customer master data
- `ps_orders` - Sales orders
- `ps_order_items` - Order line items
- `ps_rentals` - Tuxedo rentals
- `ps_rental_items` - Rental details
- `ps_customer_invoices` - AR invoices
- `ps_customer_payments` - Customer payments
- `ps_customer_payment_applications` - Payment allocations
- `ps_product_reviews` - Product ratings and reviews
- `ps_blog_posts` - Blog content
- `ps_blog_comments` - Blog comments

### Products & Inventory (7 tables)
- `ps_product_categories` - Hierarchical categories
- `ps_products` - Product catalog (retail + rental)
- `ps_warehouses` - Warehouse locations
- `ps_inventory` - Stock levels by warehouse
- `ps_inventory_transactions` - Inventory movements
- `ps_vendors` - Supplier information
- `ps_blog_authors` - Blog content creators

### Purchasing & AP (6 tables)
- `ps_purchase_orders` - Purchase orders to vendors
- `ps_purchase_order_items` - PO line items
- `ps_vendor_invoices` - AP invoices
- `ps_vendor_payments` - Payments to vendors
- `ps_payment_applications` - Payment to invoice allocation

### Audit Tables (4 tables - for testing exclusions)
- `ps_audit_log` - Change tracking
- `ps_temp_data` - Temporary working data
- `ps_session_tracking` - User session data
- `ps_error_queue` - Error logging

**Total:** 32 tables + 3 reporting views

## Installation

### Step 1: Create Schema

```bash
# Connect to Oracle as a user with CREATE TABLE privileges
sqlplus myschema/mypassword@//host:1521/ORCLPDB1 @create_petstore_schema.sql
```

This will:
- Drop any existing `PS_*` tables
- Create all table structures
- Create sequences for ID generation
- Create indexes for performance
- Create reporting views
- Grant SELECT to PUBLIC

### Step 2: Install Faker Library

```bash
source .venv/bin/activate
pip install faker
```

### Step 3: Populate with Data

```bash
python populate_petstore_data.py host:1521/ORCLPDB1 myschema mypassword
```

This generates:
- Realistic customer names, addresses, emails
- Product descriptions and pricing
- Sales orders with dates and totals
- Rental events (weddings, proms, galas)
- Product reviews with ratings 1-5 stars
- Blog posts with meaningful content
- Purchase orders and vendor invoices

**Duration:** ~2-3 minutes for full dataset

## Testing Export/Import

### Example 1: Full Schema Export

```bash
export ORACLE_PASSWORD='mypassword'

rdsdp-export --config config.toml start \
  --schema PETSTORE \
  --job-name PETSTORE_FULL_EXPORT \
  --parallel 8 \
  --follow
```

### Example 2: Export Excluding Audit Tables

```bash
rdsdp-export --config config.toml start \
  --schema PETSTORE \
  --job-name PETSTORE_NO_AUDIT \
  --exclude-table PS_AUDIT_LOG \
  --exclude-table PS_TEMP_DATA \
  --exclude-table PS_SESSION_TRACKING \
  --exclude-table PS_ERROR_QUEUE \
  --parallel 8 \
  --follow
```

### Example 3: Import to New Schema

```bash
rdsdp-import --config config.toml start \
  --source-schema PETSTORE \
  --dest-schema PETSTORE_DEV \
  --job-name PETSTORE_TO_DEV \
  --dump-prefix petstore_export \
  --exclude-table PS_AUDIT_LOG \
  --exclude-table PS_TEMP_DATA \
  --exclude-table PS_SESSION_TRACKING \
  --exclude-table PS_ERROR_QUEUE \
  --disable-constraints \
  --post-rebuild \
  --gather-stats \
  --follow
```

## Useful Queries

### Check Table Sizes

```sql
SELECT table_name, num_rows
FROM user_tables
WHERE table_name LIKE 'PS_%'
ORDER BY num_rows DESC;
```

### Customer Summary

```sql
SELECT * FROM ps_customer_summary
WHERE total_orders > 5
ORDER BY lifetime_value DESC;
```

### Inventory Low Stock Report

```sql
SELECT * FROM ps_inventory_status
WHERE needs_reorder = 'Y'
ORDER BY product_name;
```

### Accounts Payable Aging

```sql
SELECT aging_bucket, COUNT(*) as invoice_count, SUM(amount_due) as total_due
FROM ps_ap_aging
GROUP BY aging_bucket
ORDER BY aging_bucket;
```

### Top Rated Products

```sql
SELECT p.product_name,
       COUNT(r.review_id) as review_count,
       ROUND(AVG(r.rating), 2) as avg_rating
FROM ps_products p
JOIN ps_product_reviews r ON p.product_id = r.product_id
WHERE r.is_approved = 'Y'
GROUP BY p.product_name
HAVING COUNT(r.review_id) >= 5
ORDER BY avg_rating DESC, review_count DESC;
```

### Rental Calendar

```sql
SELECT event_date,
       COUNT(*) as rentals_due,
       SUM(total_rental_fee) as total_revenue
FROM ps_rentals
WHERE event_date BETWEEN SYSDATE AND SYSDATE + 30
GROUP BY event_date
ORDER BY event_date;
```

## Schema Features for Testing

### Complex Relationships
- **Parent-child hierarchies** (product categories)
- **Many-to-many** (payments to invoices)
- **Self-referencing** (blog comment replies)

### Data Types
- VARCHAR2, NUMBER, DATE, CLOB
- CHECK constraints
- GENERATED columns (virtual)
- DEFAULT values

### Indexes
- Primary keys on all tables
- Foreign key indexes
- Functional indexes
- Multi-column indexes

### Business Rules
- Rental deposits and late fees
- Loyalty points calculation
- Payment term tracking
- Inventory allocation
- Order status workflows

## Data Characteristics

### Realistic Distributions
- 75% of customers are ACTIVE
- 80% of rentals returned on time
- Product reviews skew positive (4-5 stars)
- Order dates span 1 year of history
- Inventory levels vary (0-500 units)

### Edge Cases
- Some products have no inventory
- Some rentals are late or damaged
- Some invoices are overdue
- Customer accounts can be suspended
- Products can be inactive

## Perfect for Testing

✅ **Large dataset** - Enough data to test performance
✅ **Referential integrity** - Complex foreign key chains
✅ **Multiple data types** - All common Oracle types
✅ **Business logic** - Realistic constraints and rules
✅ **Selective exports** - Easy to exclude audit tables
✅ **Schema remapping** - Test PROD → DEV migrations
✅ **Constraint handling** - Test disable/rebuild workflows

## Cleanup

```sql
-- Drop all pet store tables
BEGIN
   FOR rec IN (SELECT table_name FROM user_tables WHERE table_name LIKE 'PS_%') LOOP
      EXECUTE IMMEDIATE 'DROP TABLE ' || rec.table_name || ' CASCADE CONSTRAINTS';
   END LOOP;
END;
/
```

## Customization

Edit `populate_petstore_data.py` to adjust:
- `NUM_CUSTOMERS` - Default 500
- `NUM_PRODUCTS` - Default 200
- `NUM_ORDERS` - Default 1000
- `NUM_RENTALS` - Default 150
- `NUM_REVIEWS` - Default 800
- `NUM_BLOG_POSTS` - Default 50

Run the populate script again after editing to regenerate data.
