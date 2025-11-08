#!/usr/bin/env python3
"""
Populate Pet Store & Tuxedo Rental Database with Realistic Fake Data
Uses Faker library to generate realistic test data
"""

import oracledb
from faker import Faker
from datetime import datetime, timedelta
import random
import sys

# Initialize Faker
fake = Faker()

# Configuration
NUM_CUSTOMERS = 500
NUM_PRODUCTS = 200
NUM_VENDORS = 25
NUM_ORDERS = 1000
NUM_RENTALS = 150
NUM_REVIEWS = 800
NUM_BLOG_POSTS = 50
NUM_BLOG_COMMENTS = 300

def connect_db(dsn, user, password):
    """Connect to Oracle database."""
    print(f"Connecting to {dsn}...")
    return oracledb.connect(user=user, password=password, dsn=dsn)

def populate_product_categories(conn):
    """Create product category hierarchy."""
    print("Creating product categories...")
    categories = [
        ('PET_FOOD', 'Pet Food & Treats', None),
        ('DOG_FOOD', 'Dog Food', 'PET_FOOD'),
        ('CAT_FOOD', 'Cat Food', 'PET_FOOD'),
        ('BIRD_FOOD', 'Bird Food', 'PET_FOOD'),
        ('FISH_FOOD', 'Fish Food', 'PET_FOOD'),
        ('PET_TOYS', 'Pet Toys', None),
        ('DOG_TOYS', 'Dog Toys', 'PET_TOYS'),
        ('CAT_TOYS', 'Cat Toys', 'PET_TOYS'),
        ('PET_APPAREL', 'Pet Apparel', None),
        ('TUXEDOS', 'Formal Tuxedos', None),
        ('TUX_CLASSIC', 'Classic Tuxedos', 'TUXEDOS'),
        ('TUX_MODERN', 'Modern Tuxedos', 'TUXEDOS'),
        ('TUX_VINTAGE', 'Vintage Tuxedos', 'TUXEDOS'),
        ('TUX_ACCESS', 'Tuxedo Accessories', 'TUXEDOS'),
        ('PET_HEALTH', 'Pet Health & Wellness', None),
        ('PET_GROOMING', 'Grooming Supplies', None),
        ('AQUARIUM', 'Aquarium Supplies', None),
    ]

    with conn.cursor() as cur:
        for code, name, parent in categories:
            cur.execute("""
                INSERT INTO ps_product_categories (category_code, category_name, parent_category)
                VALUES (:1, :2, :3)
            """, [code, name, parent])
    conn.commit()
    print(f"  Created {len(categories)} categories")

def populate_warehouses(conn):
    """Create warehouse locations."""
    print("Creating warehouses...")
    warehouses = [
        ('MAIN', 'Main Warehouse', '123 Commerce Dr', 'Portland', 'OR', '97201'),
        ('EAST', 'East Coast Distribution', '456 Industrial Blvd', 'Newark', 'NJ', '07102'),
        ('WEST', 'West Coast Fulfillment', '789 Logistics Way', 'Los Angeles', 'CA', '90001'),
    ]

    with conn.cursor() as cur:
        for code, name, addr, city, state, zip_code in warehouses:
            cur.execute("""
                INSERT INTO ps_warehouses (warehouse_code, warehouse_name, address_line1, city, state, zip_code, manager_name)
                VALUES (:1, :2, :3, :4, :5, :6, :7)
            """, [code, name, addr, city, state, zip_code, fake.name()])
    conn.commit()
    print(f"  Created {len(warehouses)} warehouses")

def populate_customers(conn, num_customers):
    """Generate fake customer data."""
    print(f"Creating {num_customers} customers...")

    with conn.cursor() as cur:
        for i in range(num_customers):
            cur.execute("""
                INSERT INTO ps_customers (
                    customer_id, first_name, last_name, email, phone,
                    address_line1, city, state, zip_code,
                    customer_since, loyalty_points, account_status, preferred_contact
                ) VALUES (
                    ps_customer_seq.NEXTVAL, :1, :2, :3, :4,
                    :5, :6, :7, :8,
                    :9, :10, :11, :12
                )
            """, [
                fake.first_name(),
                fake.last_name(),
                fake.email(),
                fake.phone_number()[:20],
                fake.street_address(),
                fake.city(),
                fake.state_abbr(),
                fake.zipcode(),
                fake.date_between(start_date='-5y', end_date='today'),
                random.randint(0, 5000),
                random.choice(['ACTIVE', 'ACTIVE', 'ACTIVE', 'SUSPENDED']),  # 75% active
                random.choice(['EMAIL', 'PHONE', 'SMS'])
            ])

            if (i + 1) % 100 == 0:
                print(f"  Created {i + 1} customers...")

    conn.commit()
    print(f"  ✓ Created {num_customers} customers")

def populate_products(conn, num_products):
    """Generate fake product catalog."""
    print(f"Creating {num_products} products...")

    pet_product_names = [
        'Premium Dog Food', 'Cat Litter', 'Bird Seed Mix', 'Fish Flakes', 'Chew Toy',
        'Scratching Post', 'Dog Leash', 'Cat Collar', 'Pet Bed', 'Water Bowl',
        'Dog Treats', 'Cat Treats', 'Bird Cage', 'Fish Tank Filter', 'Pet Carrier',
        'Grooming Brush', 'Nail Clippers', 'Shampoo', 'Flea Treatment', 'Pet Vitamins'
    ]

    tuxedo_names = [
        'Classic Black Tuxedo', 'Modern Slim Fit Tux', 'Vintage 3-Piece Suit',
        'Navy Blue Tuxedo', 'Charcoal Gray Tux', 'White Dinner Jacket',
        'Bow Tie - Black', 'Bow Tie - Burgundy', 'Cummerbund Set', 'Tuxedo Vest',
        'Patent Leather Shoes', 'Tux Shirt - Pleated', 'Cufflinks - Silver', 'Pocket Square'
    ]

    categories = ['DOG_FOOD', 'CAT_FOOD', 'BIRD_FOOD', 'FISH_FOOD', 'DOG_TOYS', 'CAT_TOYS',
                  'PET_HEALTH', 'PET_GROOMING', 'TUX_CLASSIC', 'TUX_MODERN', 'TUX_ACCESS']

    with conn.cursor() as cur:
        for i in range(num_products):
            is_tuxedo = random.random() < 0.2  # 20% tuxedo items

            if is_tuxedo:
                name = random.choice(tuxedo_names) + f" #{i}"
                product_type = 'TUXEDO' if 'Tuxedo' in name or 'Tux' in name else 'ACCESSORY'
                category = random.choice(['TUX_CLASSIC', 'TUX_MODERN', 'TUX_VINTAGE', 'TUX_ACCESS'])
                cost = round(random.uniform(30, 150), 2)
                price = round(cost * 2.5, 2)
                rental_rate = round(price * 0.15, 2)  # 15% of purchase price per day
                deposit = round(price * 0.5, 2)
                is_rentable = 'Y'
            else:
                name = random.choice(pet_product_names) + f" - {fake.company()}"
                product_type = random.choice(['PET_SUPPLY', 'FOOD', 'TOY', 'APPAREL'])
                category = random.choice([c for c in categories if not c.startswith('TUX')])
                cost = round(random.uniform(5, 80), 2)
                price = round(cost * 2.0, 2)
                rental_rate = None
                deposit = None
                is_rentable = 'N'

            cur.execute("""
                INSERT INTO ps_products (
                    product_id, product_code, product_name, category_code, product_type,
                    description, unit_price, cost_price, rental_daily_rate, rental_deposit,
                    is_rentable, weight_oz, brand, reorder_point, reorder_quantity
                ) VALUES (
                    ps_product_seq.NEXTVAL, :1, :2, :3, :4,
                    :5, :6, :7, :8, :9,
                    :10, :11, :12, :13, :14
                )
            """, [
                f"SKU-{fake.bothify(text='???-#####')}",
                name,
                category,
                product_type,
                fake.text(max_nb_chars=200),
                price,
                cost,
                rental_rate,
                deposit,
                is_rentable,
                round(random.uniform(1, 100), 2),
                fake.company(),
                random.randint(5, 20),
                random.randint(25, 100)
            ])

            if (i + 1) % 50 == 0:
                print(f"  Created {i + 1} products...")

    conn.commit()
    print(f"  ✓ Created {num_products} products")

def populate_inventory(conn):
    """Set initial inventory levels."""
    print("Setting up inventory...")

    with conn.cursor() as cur:
        # Get all products and warehouses
        cur.execute("SELECT product_id FROM ps_products")
        products = [row[0] for row in cur.fetchall()]

        warehouses = ['MAIN', 'EAST', 'WEST']

        for product_id in products:
            for warehouse in warehouses:
                quantity = random.randint(0, 500)
                cur.execute("""
                    INSERT INTO ps_inventory (product_id, warehouse_code, quantity_on_hand, quantity_allocated, bin_location)
                    VALUES (:1, :2, :3, :4, :5)
                """, [product_id, warehouse, quantity, 0, f"{random.choice('ABCDEF')}{random.randint(1,99):02d}"])

    conn.commit()
    print(f"  ✓ Created inventory for {len(products)} products across 3 warehouses")

def populate_vendors(conn, num_vendors):
    """Generate fake vendor data."""
    print(f"Creating {num_vendors} vendors...")

    payment_terms = ['Net 30', 'Net 45', 'Net 60', '2/10 Net 30', 'COD']

    with conn.cursor() as cur:
        for i in range(num_vendors):
            company = fake.company()
            cur.execute("""
                INSERT INTO ps_vendors (
                    vendor_id, vendor_code, vendor_name, contact_name, email, phone,
                    address_line1, city, state, zip_code, payment_terms, tax_id
                ) VALUES (
                    ps_vendor_seq.NEXTVAL, :1, :2, :3, :4, :5,
                    :6, :7, :8, :9, :10, :11
                )
            """, [
                f"VND{i+1:03d}",
                company,
                fake.name(),
                fake.company_email(),
                fake.phone_number()[:20],
                fake.street_address(),
                fake.city(),
                fake.state_abbr(),
                fake.zipcode(),
                random.choice(payment_terms),
                fake.bothify(text='##-#######')
            ])

    conn.commit()
    print(f"  ✓ Created {num_vendors} vendors")

def populate_orders(conn, num_orders):
    """Generate fake sales orders."""
    print(f"Creating {num_orders} orders...")

    with conn.cursor() as cur:
        # Get customers and products
        cur.execute("SELECT customer_id FROM ps_customers")
        customers = [row[0] for row in cur.fetchall()]

        cur.execute("SELECT product_id, unit_price FROM ps_products WHERE is_rentable = 'N'")
        products = cur.fetchall()

        for i in range(num_orders):
            customer_id = random.choice(customers)
            order_date = fake.date_between(start_date='-1y', end_date='today')
            status = random.choice(['DELIVERED', 'DELIVERED', 'DELIVERED', 'SHIPPED', 'PROCESSING', 'CANCELLED'])

            # Create order
            cur.execute("""
                INSERT INTO ps_orders (
                    order_id, order_number, customer_id, order_date, order_status, order_type,
                    ship_address_line1, ship_city, ship_state, ship_zip,
                    payment_method, payment_status
                ) VALUES (
                    ps_order_seq.NEXTVAL, :1, :2, :3, :4, :5,
                    :6, :7, :8, :9,
                    :10, :11
                ) RETURNING order_id INTO :order_id
            """, [
                f"ORD-{fake.bothify(text='????-######')}",
                customer_id,
                order_date,
                status,
                'SALE',
                fake.street_address(),
                fake.city(),
                fake.state_abbr(),
                fake.zipcode(),
                random.choice(['CREDIT_CARD', 'DEBIT_CARD', 'PAYPAL', 'CHECK']),
                'PAID' if status == 'DELIVERED' else 'PENDING'
            ], order_id=cur.var(int))

            order_id = cur.getvalue(0)[0]

            # Add order items
            num_items = random.randint(1, 5)
            subtotal = 0

            for _ in range(num_items):
                product_id, unit_price = random.choice(products)
                quantity = random.randint(1, 3)
                line_total = round(unit_price * quantity, 2)
                subtotal += line_total

                cur.execute("""
                    INSERT INTO ps_order_items (
                        order_item_id, order_id, product_id, quantity, unit_price, line_total
                    ) VALUES (
                        ps_order_item_seq.NEXTVAL, :1, :2, :3, :4, :5
                    )
                """, [order_id, product_id, quantity, unit_price, line_total])

            # Update order totals
            tax = round(subtotal * 0.08, 2)
            shipping = round(random.uniform(5, 15), 2)
            total = subtotal + tax + shipping

            cur.execute("""
                UPDATE ps_orders
                SET subtotal = :1, tax_amount = :2, shipping_amount = :3, total_amount = :4
                WHERE order_id = :5
            """, [subtotal, tax, shipping, total, order_id])

            if (i + 1) % 100 == 0:
                conn.commit()
                print(f"  Created {i + 1} orders...")

    conn.commit()
    print(f"  ✓ Created {num_orders} orders")

def populate_rentals(conn, num_rentals):
    """Generate fake tuxedo rental data."""
    print(f"Creating {num_rentals} rentals...")

    event_types = ['Wedding', 'Prom', 'Gala', 'Corporate Event', 'Awards Ceremony', 'Black Tie Dinner']

    with conn.cursor() as cur:
        # Get customers and rentable products
        cur.execute("SELECT customer_id FROM ps_customers")
        customers = [row[0] for row in cur.fetchall()]

        cur.execute("SELECT product_id, rental_daily_rate, rental_deposit FROM ps_products WHERE is_rentable = 'Y'")
        rentable_products = cur.fetchall()

        for i in range(num_rentals):
            customer_id = random.choice(customers)
            rental_date = fake.date_between(start_date='-6m', end_date='today')
            event_date = rental_date + timedelta(days=random.randint(3, 30))
            return_due = event_date + timedelta(days=2)

            # 80% returned, 15% late, 5% still out
            rand = random.random()
            if rand < 0.80:
                status = 'RETURNED'
                actual_return = return_due + timedelta(days=random.randint(-1, 2))
            elif rand < 0.95:
                status = 'LATE'
                actual_return = None
            else:
                status = 'PICKED_UP'
                actual_return = None

            # Create rental
            cur.execute("""
                INSERT INTO ps_rentals (
                    rental_id, rental_number, customer_id, rental_date, event_date,
                    return_due_date, actual_return_date, rental_status, event_type
                ) VALUES (
                    ps_rental_seq.NEXTVAL, :1, :2, :3, :4,
                    :5, :6, :7, :8
                ) RETURNING rental_id INTO :rental_id
            """, [
                f"RENT-{fake.bothify(text='???-#####')}",
                customer_id,
                rental_date,
                event_date,
                return_due,
                actual_return,
                status,
                random.choice(event_types)
            ], rental_id=cur.var(int))

            rental_id = cur.getvalue(0)[0]

            # Add rental items (typically 1 tux + accessories)
            num_items = random.randint(2, 5)
            total_fee = 0
            total_deposit = 0

            for _ in range(num_items):
                product_id, daily_rate, deposit = random.choice(rentable_products)
                rental_days = (return_due - rental_date).days
                item_fee = daily_rate * rental_days

                total_fee += item_fee
                total_deposit += deposit

                cur.execute("""
                    INSERT INTO ps_rental_items (
                        rental_id, product_id, quantity, daily_rate, rental_days,
                        item_condition_out, item_condition_in
                    ) VALUES (
                        :1, :2, :3, :4, :5, :6, :7
                    )
                """, [
                    rental_id, product_id, 1, daily_rate, rental_days,
                    random.choice(['EXCELLENT', 'GOOD']),
                    random.choice(['EXCELLENT', 'GOOD', 'FAIR']) if status == 'RETURNED' else None
                ])

            # Update rental totals
            late_fee = round(random.uniform(0, 50), 2) if status == 'LATE' else 0

            cur.execute("""
                UPDATE ps_rentals
                SET total_rental_fee = :1, deposit_amount = :2,
                    deposit_refunded = :3, late_fee = :4
                WHERE rental_id = :5
            """, [
                total_fee,
                total_deposit,
                total_deposit if status == 'RETURNED' else 0,
                late_fee,
                rental_id
            ])

            if (i + 1) % 50 == 0:
                conn.commit()
                print(f"  Created {i + 1} rentals...")

    conn.commit()
    print(f"  ✓ Created {num_rentals} rentals")

def populate_reviews(conn, num_reviews):
    """Generate fake product reviews."""
    print(f"Creating {num_reviews} product reviews...")

    with conn.cursor() as cur:
        # Get products, customers, and orders
        cur.execute("SELECT product_id FROM ps_products")
        products = [row[0] for row in cur.fetchall()]

        cur.execute("SELECT customer_id FROM ps_customers")
        customers = [row[0] for row in cur.fetchall()]

        for i in range(num_reviews):
            product_id = random.choice(products)
            customer_id = random.choice(customers)
            rating = random.choices([1, 2, 3, 4, 5], weights=[5, 10, 20, 30, 35])[0]  # Skew toward positive

            cur.execute("""
                INSERT INTO ps_product_reviews (
                    review_id, product_id, customer_id, rating,
                    review_title, review_text, is_verified, is_approved,
                    helpful_count, unhelpful_count, review_date
                ) VALUES (
                    ps_review_seq.NEXTVAL, :1, :2, :3,
                    :4, :5, :6, :7,
                    :8, :9, :10
                )
            """, [
                product_id,
                customer_id,
                rating,
                fake.sentence(nb_words=6),
                fake.paragraph(nb_sentences=3),
                random.choice(['Y', 'N']),
                'Y',
                random.randint(0, 50),
                random.randint(0, 10),
                fake.date_between(start_date='-1y', end_date='today')
            ])

            if (i + 1) % 100 == 0:
                print(f"  Created {i + 1} reviews...")

    conn.commit()
    print(f"  ✓ Created {num_reviews} reviews")

def populate_blog(conn, num_posts, num_comments):
    """Generate fake blog content."""
    print(f"Creating {num_posts} blog posts...")

    # Create blog authors
    with conn.cursor() as cur:
        authors = []
        for i in range(5):
            name = fake.name()
            cur.execute("""
                INSERT INTO ps_blog_authors (author_id, author_name, email, bio, is_active)
                VALUES (:1, :2, :3, :4, 'Y')
                RETURNING author_id INTO :author_id
            """, [
                i + 1,
                name,
                fake.email(),
                fake.paragraph(nb_sentences=2)
            ], author_id=cur.var(int))
            authors.append(cur.getvalue(0)[0])

        # Create blog posts
        categories = ['Pet Care Tips', 'Tuxedo Fashion', 'Event Planning', 'Store News', 'Product Spotlights']

        for i in range(num_posts):
            title = fake.sentence(nb_words=8).rstrip('.')
            slug = '-'.join(title.lower().split()[:6])

            cur.execute("""
                INSERT INTO ps_blog_posts (
                    post_id, author_id, title, slug, post_content, excerpt,
                    post_status, post_category, tags, view_count, published_date
                ) VALUES (
                    ps_blog_post_seq.NEXTVAL, :1, :2, :3, :4, :5,
                    :6, :7, :8, :9, :10
                )
            """, [
                random.choice(authors),
                title,
                f"{slug}-{i}",
                '\n\n'.join([fake.paragraph(nb_sentences=5) for _ in range(3)]),
                fake.paragraph(nb_sentences=2),
                'PUBLISHED',
                random.choice(categories),
                ', '.join(fake.words(nb=3)),
                random.randint(10, 5000),
                fake.date_between(start_date='-1y', end_date='today')
            ])

    conn.commit()
    print(f"  ✓ Created {num_posts} blog posts")

    # Create blog comments
    print(f"Creating {num_comments} blog comments...")

    with conn.cursor() as cur:
        cur.execute("SELECT post_id FROM ps_blog_posts")
        posts = [row[0] for row in cur.fetchall()]

        cur.execute("SELECT customer_id FROM ps_customers")
        customers = [row[0] for row in cur.fetchall()]

        for i in range(num_comments):
            post_id = random.choice(posts)
            customer_id = random.choice(customers) if random.random() < 0.7 else None

            cur.execute("""
                INSERT INTO ps_blog_comments (
                    comment_id, post_id, customer_id, commenter_name, commenter_email,
                    comment_text, is_approved, comment_date
                ) VALUES (
                    ps_blog_comment_seq.NEXTVAL, :1, :2, :3, :4,
                    :5, :6, :7
                )
            """, [
                post_id,
                customer_id,
                fake.name(),
                fake.email() if not customer_id else None,
                fake.paragraph(nb_sentences=2),
                'Y',
                fake.date_between(start_date='-6m', end_date='today')
            ])

            if (i + 1) % 100 == 0:
                print(f"  Created {i + 1} comments...")

    conn.commit()
    print(f"  ✓ Created {num_comments} blog comments")

def populate_purchase_orders(conn):
    """Generate fake purchase orders (AP)."""
    print("Creating purchase orders and invoices...")

    with conn.cursor() as cur:
        # Get vendors and products
        cur.execute("SELECT vendor_id FROM ps_vendors")
        vendors = [row[0] for row in cur.fetchall()]

        cur.execute("SELECT product_id, cost_price FROM ps_products")
        products = cur.fetchall()

        # Create 50 purchase orders
        for i in range(50):
            vendor_id = random.choice(vendors)
            po_date = fake.date_between(start_date='-6m', end_date='today')

            cur.execute("""
                INSERT INTO ps_purchase_orders (
                    po_id, po_number, vendor_id, po_date, po_status,
                    warehouse_code, expected_date
                ) VALUES (
                    ps_purchase_order_seq.NEXTVAL, :1, :2, :3, :4,
                    :5, :6
                ) RETURNING po_id INTO :po_id
            """, [
                f"PO-{fake.bothify(text='#######')}",
                vendor_id,
                po_date,
                random.choice(['RECEIVED', 'RECEIVED', 'APPROVED', 'CLOSED']),
                random.choice(['MAIN', 'EAST', 'WEST']),
                po_date + timedelta(days=random.randint(7, 30))
            ], po_id=cur.var(int))

            po_id = cur.getvalue(0)[0]

            # Add PO items
            subtotal = 0
            for _ in range(random.randint(3, 10)):
                product_id, cost = random.choice(products)
                quantity = random.randint(10, 100)
                line_total = cost * quantity
                subtotal += line_total

                cur.execute("""
                    INSERT INTO ps_purchase_order_items (
                        po_item_id, po_id, product_id, quantity_ordered,
                        quantity_received, unit_cost, line_total
                    ) VALUES (
                        ps_po_item_seq.NEXTVAL, :1, :2, :3, :4, :5, :6
                    )
                """, [po_id, product_id, quantity, quantity, cost, line_total])

            # Update PO total
            tax = round(subtotal * 0.08, 2)
            total = subtotal + tax

            cur.execute("""
                UPDATE ps_purchase_orders
                SET subtotal = :1, tax_amount = :2, total_amount = :3
                WHERE po_id = :4
            """, [subtotal, tax, total, po_id])

            # Create vendor invoice
            invoice_date = po_date + timedelta(days=random.randint(1, 5))
            due_date = invoice_date + timedelta(days=30)

            cur.execute("""
                INSERT INTO ps_vendor_invoices (
                    invoice_id, invoice_number, vendor_id, po_id,
                    invoice_date, due_date, invoice_amount, invoice_status
                ) VALUES (
                    ps_invoice_seq.NEXTVAL, :1, :2, :3,
                    :4, :5, :6, :7
                )
            """, [
                f"INV-{fake.bothify(text='VND-######')}",
                vendor_id,
                po_id,
                invoice_date,
                due_date,
                total,
                random.choice(['PAID', 'PAID', 'OPEN', 'PARTIAL'])
            ])

    conn.commit()
    print("  ✓ Created 50 purchase orders and invoices")

def main():
    """Main execution."""
    if len(sys.argv) < 4:
        print("Usage: python populate_petstore_data.py <dsn> <user> <password>")
        print("Example: python populate_petstore_data.py localhost:1521/ORCLPDB1 myschema mypass")
        sys.exit(1)

    dsn = sys.argv[1]
    user = sys.argv[2]
    password = sys.argv[3]

    print("="*70)
    print("Pet Store & Tuxedo Rental - Data Population")
    print("="*70)

    try:
        conn = connect_db(dsn, user, password)

        # Populate in order of dependencies
        populate_product_categories(conn)
        populate_warehouses(conn)
        populate_customers(conn, NUM_CUSTOMERS)
        populate_products(conn, NUM_PRODUCTS)
        populate_inventory(conn)
        populate_vendors(conn, NUM_VENDORS)
        populate_orders(conn, NUM_ORDERS)
        populate_rentals(conn, NUM_RENTALS)
        populate_reviews(conn, NUM_REVIEWS)
        populate_blog(conn, NUM_BLOG_POSTS, NUM_BLOG_COMMENTS)
        populate_purchase_orders(conn)

        print("="*70)
        print("✅ Data population complete!")
        print("="*70)
        print(f"Summary:")
        print(f"  - {NUM_CUSTOMERS} customers")
        print(f"  - {NUM_PRODUCTS} products")
        print(f"  - {NUM_VENDORS} vendors")
        print(f"  - {NUM_ORDERS} sales orders")
        print(f"  - {NUM_RENTALS} tuxedo rentals")
        print(f"  - {NUM_REVIEWS} product reviews")
        print(f"  - {NUM_BLOG_POSTS} blog posts")
        print(f"  - {NUM_BLOG_COMMENTS} blog comments")
        print(f"  - 50 purchase orders")
        print()
        print("You can now test export/import operations!")

        conn.close()

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
