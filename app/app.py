import os
import psycopg2
from flask import Flask, jsonify, request

app = Flask(__name__)

def get_conn():
    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        dbname=os.environ.get("DB_NAME", "shop"),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connect_timeout=5,
    )

def init_db():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id SERIAL PRIMARY KEY, name TEXT NOT NULL,
                price NUMERIC(10,2) NOT NULL, image_key TEXT);
            CREATE TABLE IF NOT EXISTS orders (
                id SERIAL PRIMARY KEY, user_id TEXT NOT NULL,
                product_id INT REFERENCES products(id),
                quantity INT NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'PLACED',
                created_at TIMESTAMPTZ DEFAULT now());
        """)

@app.get("/health")
def health():
    return jsonify(status="ok")

@app.get("/products")
def list_products():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name, price, image_key FROM products ORDER BY id")
        rows = cur.fetchall()
    return jsonify([{"id": r[0], "name": r[1], "price": float(r[2]), "image_key": r[3]} for r in rows])

@app.post("/products")
def create_product():
    b = request.get_json(force=True)
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO products (name, price, image_key) VALUES (%s,%s,%s) RETURNING id",
                    (b["name"], b["price"], b.get("image_key")))
        return jsonify(id=cur.fetchone()[0]), 201

@app.post("/orders")
def create_order():
    b = request.get_json(force=True)
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO orders (user_id, product_id, quantity) VALUES (%s,%s,%s) RETURNING id",
                    (b["user_id"], b["product_id"], b.get("quantity", 1)))
        return jsonify(id=cur.fetchone()[0], status="PLACED"), 201

try:
    init_db()
except Exception as exc:
    print(f"DB init skipped: {exc}")
