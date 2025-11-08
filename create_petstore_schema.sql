-- ============================================================================
-- Pet Store & Tuxedo Rental Database Schema
-- ============================================================================
-- Business: Pet supplies sales + Tuxedo rental service
-- Features: Inventory, AP/AR, Reviews, Customer tracking, Blog
-- ============================================================================

-- Drop existing objects (if re-running)
BEGIN
   FOR rec IN (SELECT table_name FROM user_tables WHERE table_name LIKE 'PS_%') LOOP
      EXECUTE IMMEDIATE 'DROP TABLE ' || rec.table_name || ' CASCADE CONSTRAINTS';
   END LOOP;

   FOR rec IN (SELECT sequence_name FROM user_sequences WHERE sequence_name LIKE 'PS_%') LOOP
      EXECUTE IMMEDIATE 'DROP SEQUENCE ' || rec.sequence_name;
   END LOOP;
END;
/

-- ============================================================================
-- SEQUENCES
-- ============================================================================

CREATE SEQUENCE ps_customer_seq START WITH 1000 INCREMENT BY 1;
CREATE SEQUENCE ps_product_seq START WITH 1000 INCREMENT BY 1;
CREATE SEQUENCE ps_order_seq START WITH 10000 INCREMENT BY 1;
CREATE SEQUENCE ps_order_item_seq START WITH 10000 INCREMENT BY 1;
CREATE SEQUENCE ps_inventory_txn_seq START WITH 10000 INCREMENT BY 1;
CREATE SEQUENCE ps_vendor_seq START WITH 100 INCREMENT BY 1;
CREATE SEQUENCE ps_purchase_order_seq START WITH 5000 INCREMENT BY 1;
CREATE SEQUENCE ps_po_item_seq START WITH 5000 INCREMENT BY 1;
CREATE SEQUENCE ps_invoice_seq START WITH 20000 INCREMENT BY 1;
CREATE SEQUENCE ps_payment_seq START WITH 20000 INCREMENT BY 1;
CREATE SEQUENCE ps_review_seq START WITH 1000 INCREMENT BY 1;
CREATE SEQUENCE ps_blog_post_seq START WITH 100 INCREMENT BY 1;
CREATE SEQUENCE ps_blog_comment_seq START WITH 1000 INCREMENT BY 1;
CREATE SEQUENCE ps_rental_seq START WITH 5000 INCREMENT BY 1;

-- ============================================================================
-- CUSTOMER MANAGEMENT
-- ============================================================================

CREATE TABLE ps_customers (
    customer_id         NUMBER PRIMARY KEY,
    first_name          VARCHAR2(50) NOT NULL,
    last_name           VARCHAR2(50) NOT NULL,
    email               VARCHAR2(100) UNIQUE NOT NULL,
    phone               VARCHAR2(20),
    address_line1       VARCHAR2(100),
    address_line2       VARCHAR2(100),
    city                VARCHAR2(50),
    state               VARCHAR2(2),
    zip_code            VARCHAR2(10),
    country             VARCHAR2(50) DEFAULT 'USA',
    customer_since      DATE DEFAULT SYSDATE,
    loyalty_points      NUMBER DEFAULT 0,
    account_status      VARCHAR2(20) DEFAULT 'ACTIVE' CHECK (account_status IN ('ACTIVE', 'SUSPENDED', 'CLOSED')),
    preferred_contact   VARCHAR2(20) DEFAULT 'EMAIL' CHECK (preferred_contact IN ('EMAIL', 'PHONE', 'SMS')),
    notes               CLOB,
    created_date        DATE DEFAULT SYSDATE,
    updated_date        DATE DEFAULT SYSDATE
);

CREATE INDEX idx_ps_customers_email ON ps_customers(email);
CREATE INDEX idx_ps_customers_name ON ps_customers(last_name, first_name);

-- ============================================================================
-- PRODUCT CATALOG
-- ============================================================================

CREATE TABLE ps_product_categories (
    category_code       VARCHAR2(20) PRIMARY KEY,
    category_name       VARCHAR2(50) NOT NULL,
    parent_category     VARCHAR2(20),
    description         VARCHAR2(500),
    CONSTRAINT fk_ps_cat_parent FOREIGN KEY (parent_category) REFERENCES ps_product_categories(category_code)
);

CREATE TABLE ps_products (
    product_id          NUMBER PRIMARY KEY,
    product_code        VARCHAR2(50) UNIQUE NOT NULL,
    product_name        VARCHAR2(200) NOT NULL,
    category_code       VARCHAR2(20) NOT NULL,
    product_type        VARCHAR2(20) NOT NULL CHECK (product_type IN ('PET_SUPPLY', 'TUXEDO', 'ACCESSORY', 'FOOD', 'TOY', 'APPAREL')),
    description         CLOB,
    unit_price          NUMBER(10,2) NOT NULL,
    cost_price          NUMBER(10,2),
    rental_daily_rate   NUMBER(10,2),  -- For tuxedos
    rental_deposit      NUMBER(10,2),  -- Security deposit for rentals
    is_rentable         CHAR(1) DEFAULT 'N' CHECK (is_rentable IN ('Y', 'N')),
    is_active           CHAR(1) DEFAULT 'Y' CHECK (is_active IN ('Y', 'N')),
    weight_oz           NUMBER(8,2),
    dimensions          VARCHAR2(50),  -- LxWxH in inches
    brand               VARCHAR2(50),
    supplier_sku        VARCHAR2(50),
    reorder_point       NUMBER DEFAULT 10,
    reorder_quantity    NUMBER DEFAULT 50,
    created_date        DATE DEFAULT SYSDATE,
    updated_date        DATE DEFAULT SYSDATE,
    CONSTRAINT fk_ps_prod_cat FOREIGN KEY (category_code) REFERENCES ps_product_categories(category_code)
);

CREATE INDEX idx_ps_products_cat ON ps_products(category_code);
CREATE INDEX idx_ps_products_type ON ps_products(product_type);

-- ============================================================================
-- INVENTORY MANAGEMENT
-- ============================================================================

CREATE TABLE ps_warehouses (
    warehouse_code      VARCHAR2(10) PRIMARY KEY,
    warehouse_name      VARCHAR2(100) NOT NULL,
    address_line1       VARCHAR2(100),
    city                VARCHAR2(50),
    state               VARCHAR2(2),
    zip_code            VARCHAR2(10),
    manager_name        VARCHAR2(100),
    is_active           CHAR(1) DEFAULT 'Y' CHECK (is_active IN ('Y', 'N'))
);

CREATE TABLE ps_inventory (
    product_id          NUMBER NOT NULL,
    warehouse_code      VARCHAR2(10) NOT NULL,
    quantity_on_hand    NUMBER DEFAULT 0,
    quantity_allocated  NUMBER DEFAULT 0,  -- Reserved for orders
    quantity_available  NUMBER GENERATED ALWAYS AS (quantity_on_hand - quantity_allocated) VIRTUAL,
    last_counted_date   DATE,
    bin_location        VARCHAR2(20),
    PRIMARY KEY (product_id, warehouse_code),
    CONSTRAINT fk_ps_inv_prod FOREIGN KEY (product_id) REFERENCES ps_products(product_id),
    CONSTRAINT fk_ps_inv_wh FOREIGN KEY (warehouse_code) REFERENCES ps_warehouses(warehouse_code)
);

CREATE TABLE ps_inventory_transactions (
    transaction_id      NUMBER PRIMARY KEY,
    product_id          NUMBER NOT NULL,
    warehouse_code      VARCHAR2(10) NOT NULL,
    transaction_type    VARCHAR2(20) NOT NULL CHECK (transaction_type IN ('RECEIPT', 'SALE', 'ADJUSTMENT', 'TRANSFER', 'RENTAL', 'RETURN')),
    quantity            NUMBER NOT NULL,
    reference_type      VARCHAR2(20),  -- ORDER, PO, RENTAL, etc.
    reference_id        NUMBER,
    transaction_date    DATE DEFAULT SYSDATE,
    notes               VARCHAR2(500),
    CONSTRAINT fk_ps_invtxn_prod FOREIGN KEY (product_id) REFERENCES ps_products(product_id),
    CONSTRAINT fk_ps_invtxn_wh FOREIGN KEY (warehouse_code) REFERENCES ps_warehouses(warehouse_code)
);

CREATE INDEX idx_ps_invtxn_prod ON ps_inventory_transactions(product_id);
CREATE INDEX idx_ps_invtxn_date ON ps_inventory_transactions(transaction_date);

-- ============================================================================
-- SALES ORDERS
-- ============================================================================

CREATE TABLE ps_orders (
    order_id            NUMBER PRIMARY KEY,
    order_number        VARCHAR2(50) UNIQUE NOT NULL,
    customer_id         NUMBER NOT NULL,
    order_date          DATE DEFAULT SYSDATE,
    order_status        VARCHAR2(20) DEFAULT 'PENDING' CHECK (order_status IN ('PENDING', 'PROCESSING', 'SHIPPED', 'DELIVERED', 'CANCELLED', 'RETURNED')),
    order_type          VARCHAR2(20) DEFAULT 'SALE' CHECK (order_type IN ('SALE', 'RENTAL', 'MIXED')),
    subtotal            NUMBER(10,2) DEFAULT 0,
    tax_amount          NUMBER(10,2) DEFAULT 0,
    shipping_amount     NUMBER(10,2) DEFAULT 0,
    discount_amount     NUMBER(10,2) DEFAULT 0,
    total_amount        NUMBER(10,2) DEFAULT 0,
    payment_method      VARCHAR2(20),
    payment_status      VARCHAR2(20) DEFAULT 'PENDING' CHECK (payment_status IN ('PENDING', 'PAID', 'PARTIAL', 'REFUNDED')),
    ship_address_line1  VARCHAR2(100),
    ship_city           VARCHAR2(50),
    ship_state          VARCHAR2(2),
    ship_zip            VARCHAR2(10),
    tracking_number     VARCHAR2(100),
    shipped_date        DATE,
    delivered_date      DATE,
    notes               CLOB,
    created_date        DATE DEFAULT SYSDATE,
    updated_date        DATE DEFAULT SYSDATE,
    CONSTRAINT fk_ps_order_cust FOREIGN KEY (customer_id) REFERENCES ps_customers(customer_id)
);

CREATE INDEX idx_ps_orders_cust ON ps_orders(customer_id);
CREATE INDEX idx_ps_orders_date ON ps_orders(order_date);
CREATE INDEX idx_ps_orders_status ON ps_orders(order_status);

CREATE TABLE ps_order_items (
    order_item_id       NUMBER PRIMARY KEY,
    order_id            NUMBER NOT NULL,
    product_id          NUMBER NOT NULL,
    quantity            NUMBER NOT NULL,
    unit_price          NUMBER(10,2) NOT NULL,
    discount_amount     NUMBER(10,2) DEFAULT 0,
    line_total          NUMBER(10,2) NOT NULL,
    is_rental           CHAR(1) DEFAULT 'N' CHECK (is_rental IN ('Y', 'N')),
    CONSTRAINT fk_ps_orderitem_order FOREIGN KEY (order_id) REFERENCES ps_orders(order_id),
    CONSTRAINT fk_ps_orderitem_prod FOREIGN KEY (product_id) REFERENCES ps_products(product_id)
);

CREATE INDEX idx_ps_orderitems_order ON ps_order_items(order_id);
CREATE INDEX idx_ps_orderitems_prod ON ps_order_items(product_id);

-- ============================================================================
-- TUXEDO RENTAL MANAGEMENT
-- ============================================================================

CREATE TABLE ps_rentals (
    rental_id           NUMBER PRIMARY KEY,
    rental_number       VARCHAR2(50) UNIQUE NOT NULL,
    customer_id         NUMBER NOT NULL,
    order_id            NUMBER,  -- Link to order if purchased together
    rental_date         DATE DEFAULT SYSDATE,
    event_date          DATE NOT NULL,
    return_due_date     DATE NOT NULL,
    actual_return_date  DATE,
    rental_status       VARCHAR2(20) DEFAULT 'RESERVED' CHECK (rental_status IN ('RESERVED', 'PICKED_UP', 'RETURNED', 'LATE', 'DAMAGED', 'LOST')),
    total_rental_fee    NUMBER(10,2) NOT NULL,
    deposit_amount      NUMBER(10,2) DEFAULT 0,
    deposit_refunded    NUMBER(10,2) DEFAULT 0,
    damage_fee          NUMBER(10,2) DEFAULT 0,
    late_fee            NUMBER(10,2) DEFAULT 0,
    event_type          VARCHAR2(50),  -- Wedding, Prom, Gala, etc.
    notes               CLOB,
    created_date        DATE DEFAULT SYSDATE,
    updated_date        DATE DEFAULT SYSDATE,
    CONSTRAINT fk_ps_rental_cust FOREIGN KEY (customer_id) REFERENCES ps_customers(customer_id),
    CONSTRAINT fk_ps_rental_order FOREIGN KEY (order_id) REFERENCES ps_orders(order_id)
);

CREATE INDEX idx_ps_rentals_cust ON ps_rentals(customer_id);
CREATE INDEX idx_ps_rentals_event ON ps_rentals(event_date);
CREATE INDEX idx_ps_rentals_status ON ps_rentals(rental_status);

CREATE TABLE ps_rental_items (
    rental_id           NUMBER NOT NULL,
    product_id          NUMBER NOT NULL,
    quantity            NUMBER DEFAULT 1,
    daily_rate          NUMBER(10,2) NOT NULL,
    rental_days         NUMBER NOT NULL,
    item_condition_out  VARCHAR2(20) DEFAULT 'EXCELLENT',
    item_condition_in   VARCHAR2(20),
    damage_notes        VARCHAR2(500),
    PRIMARY KEY (rental_id, product_id),
    CONSTRAINT fk_ps_rentalitem_rental FOREIGN KEY (rental_id) REFERENCES ps_rentals(rental_id),
    CONSTRAINT fk_ps_rentalitem_prod FOREIGN KEY (product_id) REFERENCES ps_products(product_id)
);

-- ============================================================================
-- VENDOR & PURCHASING (Accounts Payable)
-- ============================================================================

CREATE TABLE ps_vendors (
    vendor_id           NUMBER PRIMARY KEY,
    vendor_code         VARCHAR2(20) UNIQUE NOT NULL,
    vendor_name         VARCHAR2(100) NOT NULL,
    contact_name        VARCHAR2(100),
    email               VARCHAR2(100),
    phone               VARCHAR2(20),
    address_line1       VARCHAR2(100),
    city                VARCHAR2(50),
    state               VARCHAR2(2),
    zip_code            VARCHAR2(10),
    country             VARCHAR2(50) DEFAULT 'USA',
    payment_terms       VARCHAR2(50),  -- Net 30, Net 60, etc.
    tax_id              VARCHAR2(20),
    vendor_status       VARCHAR2(20) DEFAULT 'ACTIVE' CHECK (vendor_status IN ('ACTIVE', 'INACTIVE', 'SUSPENDED')),
    notes               CLOB,
    created_date        DATE DEFAULT SYSDATE
);

CREATE TABLE ps_purchase_orders (
    po_id               NUMBER PRIMARY KEY,
    po_number           VARCHAR2(50) UNIQUE NOT NULL,
    vendor_id           NUMBER NOT NULL,
    po_date             DATE DEFAULT SYSDATE,
    po_status           VARCHAR2(20) DEFAULT 'DRAFT' CHECK (po_status IN ('DRAFT', 'SUBMITTED', 'APPROVED', 'RECEIVED', 'CLOSED', 'CANCELLED')),
    warehouse_code      VARCHAR2(10) NOT NULL,
    subtotal            NUMBER(10,2) DEFAULT 0,
    tax_amount          NUMBER(10,2) DEFAULT 0,
    shipping_amount     NUMBER(10,2) DEFAULT 0,
    total_amount        NUMBER(10,2) DEFAULT 0,
    expected_date       DATE,
    received_date       DATE,
    notes               CLOB,
    created_date        DATE DEFAULT SYSDATE,
    approved_date       DATE,
    approved_by         VARCHAR2(100),
    CONSTRAINT fk_ps_po_vendor FOREIGN KEY (vendor_id) REFERENCES ps_vendors(vendor_id),
    CONSTRAINT fk_ps_po_wh FOREIGN KEY (warehouse_code) REFERENCES ps_warehouses(warehouse_code)
);

CREATE INDEX idx_ps_po_vendor ON ps_purchase_orders(vendor_id);
CREATE INDEX idx_ps_po_date ON ps_purchase_orders(po_date);

CREATE TABLE ps_purchase_order_items (
    po_item_id          NUMBER PRIMARY KEY,
    po_id               NUMBER NOT NULL,
    product_id          NUMBER NOT NULL,
    quantity_ordered    NUMBER NOT NULL,
    quantity_received   NUMBER DEFAULT 0,
    unit_cost           NUMBER(10,2) NOT NULL,
    line_total          NUMBER(10,2) NOT NULL,
    CONSTRAINT fk_ps_poitem_po FOREIGN KEY (po_id) REFERENCES ps_purchase_orders(po_id),
    CONSTRAINT fk_ps_poitem_prod FOREIGN KEY (product_id) REFERENCES ps_products(product_id)
);

CREATE TABLE ps_vendor_invoices (
    invoice_id          NUMBER PRIMARY KEY,
    invoice_number      VARCHAR2(50) NOT NULL,
    vendor_id           NUMBER NOT NULL,
    po_id               NUMBER,
    invoice_date        DATE NOT NULL,
    due_date            DATE NOT NULL,
    invoice_amount      NUMBER(10,2) NOT NULL,
    amount_paid         NUMBER(10,2) DEFAULT 0,
    amount_due          NUMBER GENERATED ALWAYS AS (invoice_amount - amount_paid) VIRTUAL,
    invoice_status      VARCHAR2(20) DEFAULT 'OPEN' CHECK (invoice_status IN ('OPEN', 'PARTIAL', 'PAID', 'OVERDUE', 'DISPUTED')),
    notes               CLOB,
    created_date        DATE DEFAULT SYSDATE,
    CONSTRAINT fk_ps_invoice_vendor FOREIGN KEY (vendor_id) REFERENCES ps_vendors(vendor_id),
    CONSTRAINT fk_ps_invoice_po FOREIGN KEY (po_id) REFERENCES ps_purchase_orders(po_id)
);

CREATE INDEX idx_ps_invoices_vendor ON ps_vendor_invoices(vendor_id);
CREATE INDEX idx_ps_invoices_status ON ps_vendor_invoices(invoice_status);

CREATE TABLE ps_vendor_payments (
    payment_id          NUMBER PRIMARY KEY,
    vendor_id           NUMBER NOT NULL,
    payment_date        DATE DEFAULT SYSDATE,
    payment_amount      NUMBER(10,2) NOT NULL,
    payment_method      VARCHAR2(20),  -- CHECK, ACH, WIRE, CREDIT_CARD
    check_number        VARCHAR2(50),
    reference_number    VARCHAR2(100),
    notes               VARCHAR2(500),
    CONSTRAINT fk_ps_payment_vendor FOREIGN KEY (vendor_id) REFERENCES ps_vendors(vendor_id)
);

-- Link payments to invoices (one payment can apply to multiple invoices)
CREATE TABLE ps_payment_applications (
    payment_id          NUMBER NOT NULL,
    invoice_id          NUMBER NOT NULL,
    applied_amount      NUMBER(10,2) NOT NULL,
    PRIMARY KEY (payment_id, invoice_id),
    CONSTRAINT fk_ps_payapp_payment FOREIGN KEY (payment_id) REFERENCES ps_vendor_payments(payment_id),
    CONSTRAINT fk_ps_payapp_invoice FOREIGN KEY (invoice_id) REFERENCES ps_vendor_invoices(invoice_id)
);

-- ============================================================================
-- ACCOUNTS RECEIVABLE
-- ============================================================================

CREATE TABLE ps_customer_invoices (
    invoice_id          NUMBER PRIMARY KEY,
    invoice_number      VARCHAR2(50) UNIQUE NOT NULL,
    customer_id         NUMBER NOT NULL,
    order_id            NUMBER,
    rental_id           NUMBER,
    invoice_date        DATE DEFAULT SYSDATE,
    due_date            DATE NOT NULL,
    invoice_amount      NUMBER(10,2) NOT NULL,
    amount_paid         NUMBER(10,2) DEFAULT 0,
    amount_due          NUMBER GENERATED ALWAYS AS (invoice_amount - amount_paid) VIRTUAL,
    invoice_status      VARCHAR2(20) DEFAULT 'OPEN' CHECK (invoice_status IN ('OPEN', 'PARTIAL', 'PAID', 'OVERDUE', 'WRITTEN_OFF')),
    notes               CLOB,
    created_date        DATE DEFAULT SYSDATE,
    CONSTRAINT fk_ps_custinv_cust FOREIGN KEY (customer_id) REFERENCES ps_customers(customer_id),
    CONSTRAINT fk_ps_custinv_order FOREIGN KEY (order_id) REFERENCES ps_orders(order_id),
    CONSTRAINT fk_ps_custinv_rental FOREIGN KEY (rental_id) REFERENCES ps_rentals(rental_id)
);

CREATE INDEX idx_ps_custinv_cust ON ps_customer_invoices(customer_id);
CREATE INDEX idx_ps_custinv_status ON ps_customer_invoices(invoice_status);

CREATE TABLE ps_customer_payments (
    payment_id          NUMBER PRIMARY KEY,
    customer_id         NUMBER NOT NULL,
    payment_date        DATE DEFAULT SYSDATE,
    payment_amount      NUMBER(10,2) NOT NULL,
    payment_method      VARCHAR2(20),
    transaction_id      VARCHAR2(100),  -- CC auth code, check number, etc.
    notes               VARCHAR2(500),
    CONSTRAINT fk_ps_custpay_cust FOREIGN KEY (customer_id) REFERENCES ps_customers(customer_id)
);

CREATE TABLE ps_customer_payment_applications (
    payment_id          NUMBER NOT NULL,
    invoice_id          NUMBER NOT NULL,
    applied_amount      NUMBER(10,2) NOT NULL,
    PRIMARY KEY (payment_id, invoice_id),
    CONSTRAINT fk_ps_custpayapp_pay FOREIGN KEY (payment_id) REFERENCES ps_customer_payments(payment_id),
    CONSTRAINT fk_ps_custpayapp_inv FOREIGN KEY (invoice_id) REFERENCES ps_customer_invoices(invoice_id)
);

-- ============================================================================
-- PRODUCT REVIEWS
-- ============================================================================

CREATE TABLE ps_product_reviews (
    review_id           NUMBER PRIMARY KEY,
    product_id          NUMBER NOT NULL,
    customer_id         NUMBER NOT NULL,
    order_id            NUMBER,  -- Verified purchase
    rating              NUMBER(1) NOT NULL CHECK (rating BETWEEN 1 AND 5),
    review_title        VARCHAR2(200),
    review_text         CLOB,
    is_verified         CHAR(1) DEFAULT 'N' CHECK (is_verified IN ('Y', 'N')),
    is_approved         CHAR(1) DEFAULT 'N' CHECK (is_approved IN ('Y', 'N')),
    helpful_count       NUMBER DEFAULT 0,
    unhelpful_count     NUMBER DEFAULT 0,
    review_date         DATE DEFAULT SYSDATE,
    approved_date       DATE,
    CONSTRAINT fk_ps_review_prod FOREIGN KEY (product_id) REFERENCES ps_products(product_id),
    CONSTRAINT fk_ps_review_cust FOREIGN KEY (customer_id) REFERENCES ps_customers(customer_id),
    CONSTRAINT fk_ps_review_order FOREIGN KEY (order_id) REFERENCES ps_orders(order_id)
);

CREATE INDEX idx_ps_reviews_prod ON ps_product_reviews(product_id);
CREATE INDEX idx_ps_reviews_cust ON ps_product_reviews(customer_id);
CREATE INDEX idx_ps_reviews_rating ON ps_product_reviews(rating);

-- ============================================================================
-- BLOG
-- ============================================================================

CREATE TABLE ps_blog_authors (
    author_id           NUMBER PRIMARY KEY,
    author_name         VARCHAR2(100) NOT NULL,
    email               VARCHAR2(100) UNIQUE,
    bio                 CLOB,
    photo_url           VARCHAR2(500),
    is_active           CHAR(1) DEFAULT 'Y' CHECK (is_active IN ('Y', 'N')),
    created_date        DATE DEFAULT SYSDATE
);

CREATE TABLE ps_blog_posts (
    post_id             NUMBER PRIMARY KEY,
    author_id           NUMBER NOT NULL,
    title               VARCHAR2(500) NOT NULL,
    slug                VARCHAR2(500) UNIQUE NOT NULL,  -- URL-friendly title
    post_content        CLOB NOT NULL,
    excerpt             VARCHAR2(1000),
    featured_image_url  VARCHAR2(500),
    post_status         VARCHAR2(20) DEFAULT 'DRAFT' CHECK (post_status IN ('DRAFT', 'PUBLISHED', 'ARCHIVED')),
    post_category       VARCHAR2(50),  -- Pet Care, Tuxedo Tips, Events, etc.
    tags                VARCHAR2(500),  -- Comma-separated
    view_count          NUMBER DEFAULT 0,
    published_date      DATE,
    created_date        DATE DEFAULT SYSDATE,
    updated_date        DATE DEFAULT SYSDATE,
    CONSTRAINT fk_ps_post_author FOREIGN KEY (author_id) REFERENCES ps_blog_authors(author_id)
);

CREATE INDEX idx_ps_posts_author ON ps_blog_posts(author_id);
CREATE INDEX idx_ps_posts_status ON ps_blog_posts(post_status);
CREATE INDEX idx_ps_posts_published ON ps_blog_posts(published_date);

CREATE TABLE ps_blog_comments (
    comment_id          NUMBER PRIMARY KEY,
    post_id             NUMBER NOT NULL,
    customer_id         NUMBER,  -- NULL for anonymous
    commenter_name      VARCHAR2(100) NOT NULL,
    commenter_email     VARCHAR2(100),
    comment_text        CLOB NOT NULL,
    is_approved         CHAR(1) DEFAULT 'N' CHECK (is_approved IN ('Y', 'N')),
    parent_comment_id   NUMBER,  -- For nested replies
    comment_date        DATE DEFAULT SYSDATE,
    approved_date       DATE,
    CONSTRAINT fk_ps_comment_post FOREIGN KEY (post_id) REFERENCES ps_blog_posts(post_id),
    CONSTRAINT fk_ps_comment_cust FOREIGN KEY (customer_id) REFERENCES ps_customers(customer_id),
    CONSTRAINT fk_ps_comment_parent FOREIGN KEY (parent_comment_id) REFERENCES ps_blog_comments(comment_id)
);

CREATE INDEX idx_ps_comments_post ON ps_blog_comments(post_id);
CREATE INDEX idx_ps_comments_date ON ps_blog_comments(comment_date);

-- ============================================================================
-- AUDIT TABLES (intentionally left for testing exclusions)
-- ============================================================================

CREATE TABLE ps_audit_log (
    audit_id            NUMBER PRIMARY KEY,
    table_name          VARCHAR2(50),
    operation           VARCHAR2(20),
    old_values          CLOB,
    new_values          CLOB,
    changed_by          VARCHAR2(100),
    changed_date        DATE DEFAULT SYSDATE
);

CREATE TABLE ps_temp_data (
    temp_id             NUMBER PRIMARY KEY,
    temp_data           CLOB,
    created_date        DATE DEFAULT SYSDATE
);

CREATE TABLE ps_session_tracking (
    session_id          NUMBER PRIMARY KEY,
    customer_id         NUMBER,
    session_start       DATE,
    session_end         DATE,
    page_views          NUMBER,
    CONSTRAINT fk_ps_session_cust FOREIGN KEY (customer_id) REFERENCES ps_customers(customer_id)
);

CREATE TABLE ps_error_queue (
    error_id            NUMBER PRIMARY KEY,
    error_message       VARCHAR2(4000),
    error_stack         CLOB,
    error_date          DATE DEFAULT SYSDATE,
    resolved            CHAR(1) DEFAULT 'N'
);

-- ============================================================================
-- VIEWS FOR REPORTING
-- ============================================================================

CREATE OR REPLACE VIEW ps_inventory_status AS
SELECT
    p.product_id,
    p.product_code,
    p.product_name,
    p.product_type,
    i.warehouse_code,
    i.quantity_on_hand,
    i.quantity_allocated,
    i.quantity_available,
    p.reorder_point,
    CASE WHEN i.quantity_available <= p.reorder_point THEN 'Y' ELSE 'N' END as needs_reorder
FROM ps_products p
LEFT JOIN ps_inventory i ON p.product_id = i.product_id;

CREATE OR REPLACE VIEW ps_customer_summary AS
SELECT
    c.customer_id,
    c.first_name || ' ' || c.last_name as customer_name,
    c.email,
    c.customer_since,
    c.loyalty_points,
    COUNT(DISTINCT o.order_id) as total_orders,
    NVL(SUM(o.total_amount), 0) as lifetime_value,
    MAX(o.order_date) as last_order_date
FROM ps_customers c
LEFT JOIN ps_orders o ON c.customer_id = o.customer_id
GROUP BY c.customer_id, c.first_name, c.last_name, c.email, c.customer_since, c.loyalty_points;

CREATE OR REPLACE VIEW ps_ap_aging AS
SELECT
    v.vendor_id,
    v.vendor_name,
    i.invoice_id,
    i.invoice_number,
    i.invoice_date,
    i.due_date,
    i.invoice_amount,
    i.amount_paid,
    i.amount_due,
    TRUNC(SYSDATE - i.due_date) as days_overdue,
    CASE
        WHEN SYSDATE <= i.due_date THEN 'CURRENT'
        WHEN TRUNC(SYSDATE - i.due_date) BETWEEN 1 AND 30 THEN '1-30 DAYS'
        WHEN TRUNC(SYSDATE - i.due_date) BETWEEN 31 AND 60 THEN '31-60 DAYS'
        WHEN TRUNC(SYSDATE - i.due_date) BETWEEN 61 AND 90 THEN '61-90 DAYS'
        ELSE '90+ DAYS'
    END as aging_bucket
FROM ps_vendors v
JOIN ps_vendor_invoices i ON v.vendor_id = i.vendor_id
WHERE i.invoice_status IN ('OPEN', 'PARTIAL', 'OVERDUE');

COMMIT;

-- Grant select on all tables for reporting
BEGIN
    FOR rec IN (SELECT table_name FROM user_tables WHERE table_name LIKE 'PS_%') LOOP
        EXECUTE IMMEDIATE 'GRANT SELECT ON ' || rec.table_name || ' TO PUBLIC';
    END LOOP;
END;
/

PROMPT Schema creation complete!
PROMPT Run populate_petstore_data.py to load sample data
