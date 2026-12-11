"""Builds a sample warehouse (SQLite) shaped like BSM's ERP + FMS data.

This is fake data so the agent can be built and tested before the real
ERP export is connected. Later the same tables come from the sync jobs
into Postgres (Supabase), and the SQL tools stay the same.
"""

import random
import sqlite3
from datetime import date, timedelta

from .config import WAREHOUSE_DB

SUPPLIERS = ["Shree Yarn Traders", "Kaveri Dyes", "Mahalaxmi Polyester", "Surat Zari Works", "Raghav Packaging",
             "Ambika Chemicals", "Navkar Fibres", "Jay Bhavani Spares", "Om Sai Logistics", "Gokul Silk Yarn"]
CUSTOMERS = ["Varanasi Saree Emporium", "Kolkata Fabrics", "Jaipur Textiles", "Delhi Cloth House", "Ludhiana Garments",
             "Chennai Silks Depot", "Hyderabad Fashion", "Indore Wholesale", "Pune Drapes", "Nagpur Traders",
             "Bhopal Saree Kendra", "Lucknow Chikan House"]
CITIES = ["Surat", "Varanasi", "Kolkata", "Jaipur", "Delhi", "Ludhiana", "Chennai", "Hyderabad", "Indore", "Pune"]
SALESMEN = ["Rakesh", "Imran", "Suresh", "Neha"]
ITEMS = ["Polyester yarn 75D", "Viscose yarn 30s", "Reactive dye red", "Zari thread gold", "Packing box", "Loom spare shuttle",
         "Silk yarn 20/22", "Acid dye blue", "Starch", "Cone paper"]
DOERS = [("Mukesh K", "Sanjay (Weaving HOD)"), ("Pooja S", "Anita (Dyeing HOD)"), ("Ramesh T", "Sanjay (Weaving HOD)"),
         ("Farhan A", "Vikas (Dispatch HOD)"), ("Kiran P", "Anita (Dyeing HOD)"), ("Deepa M", "Vikas (Dispatch HOD)")]
STEPS = [("Order", "Order confirm"), ("Dyeing", "Lab dip approval"), ("Dyeing", "Bulk dyeing"), ("Weaving", "Beam ready"),
         ("Weaving", "Grey fabric"), ("Dispatch", "Packing"), ("Dispatch", "Invoice + LR")]


def build(force: bool = False) -> None:
    if WAREHOUSE_DB.exists() and not force:
        return
    WAREHOUSE_DB.unlink(missing_ok=True)
    rnd = random.Random(42)
    today = date.today()
    con = sqlite3.connect(WAREHOUSE_DB)
    cur = con.cursor()
    cur.executescript("""
    CREATE TABLE parties (party_id INTEGER PRIMARY KEY, name TEXT, city TEXT, type TEXT, salesman TEXT);
    CREATE TABLE purchase_orders (po_no TEXT PRIMARY KEY, po_date TEXT, supplier_id INTEGER, status TEXT);
    CREATE TABLE po_lines (line_id INTEGER PRIMARY KEY, po_no TEXT, item TEXT, qty REAL, rate REAL, value REAL,
        quotation_no TEXT, indent_no TEXT, rate_list_id TEXT);
    CREATE TABLE invoices (invoice_no TEXT PRIMARY KEY, customer_id INTEGER, invoice_date TEXT, due_date TEXT,
        amount REAL, paid REAL);
    CREATE TABLE fms_tasks (task_id INTEGER PRIMARY KEY, order_no TEXT, process TEXT, step TEXT, doer TEXT, hod TEXT,
        planned_date TEXT, actual_date TEXT);
    """)
    pid = 0
    supplier_ids, customer_ids = [], []
    for name in SUPPLIERS:
        pid += 1
        supplier_ids.append(pid)
        cur.execute("INSERT INTO parties VALUES (?,?,?,?,?)", (pid, name, "Surat", "supplier", None))
    for name in CUSTOMERS:
        pid += 1
        customer_ids.append(pid)
        cur.execute("INSERT INTO parties VALUES (?,?,?,?,?)", (pid, name, rnd.choice(CITIES), "customer", rnd.choice(SALESMEN)))

    line_id = 0
    for n in range(1, 241):
        po_no = f"PO-{2300 + n}"
        po_date = today - timedelta(days=rnd.randint(1, 240))
        cur.execute("INSERT INTO purchase_orders VALUES (?,?,?,?)",
                    (po_no, po_date.isoformat(), rnd.choice(supplier_ids), rnd.choice(["Open", "Closed", "Closed", "Partial"])))
        for _ in range(rnd.randint(2, 8)):
            line_id += 1
            qty = rnd.randint(10, 900)
            rate = round(rnd.uniform(40, 420), 2)
            r = rnd.random()
            quotation = f"QT-{rnd.randint(1000, 9999)}" if r < 0.80 else None
            indent = f"IND-{rnd.randint(100, 999)}" if 0.80 <= r < 0.90 else None
            rate_list = f"RL-{rnd.randint(10, 99)}" if 0.85 <= r < 0.90 else None
            cur.execute("INSERT INTO po_lines VALUES (?,?,?,?,?,?,?,?,?)",
                        (line_id, po_no, rnd.choice(ITEMS), qty, rate, round(qty * rate, 2), quotation, indent, rate_list))

    for n in range(1, 401):
        inv_date = today - timedelta(days=rnd.randint(5, 260))
        amount = round(rnd.uniform(20_000, 900_000), 2)
        paid = amount if rnd.random() < 0.55 else round(amount * rnd.choice([0, 0, 0.3, 0.5]), 2)
        cur.execute("INSERT INTO invoices VALUES (?,?,?,?,?,?)",
                    (f"INV-{5000 + n}", rnd.choice(customer_ids), inv_date.isoformat(),
                     (inv_date + timedelta(days=45)).isoformat(), amount, paid))

    task_id = 0
    for n in range(1, 61):
        order_no = f"SO-{800 + n}"
        start = today - timedelta(days=rnd.randint(0, 40))
        for i, (process, step) in enumerate(STEPS):
            task_id += 1
            doer, hod = rnd.choice(DOERS)
            planned = start + timedelta(days=i * 3)
            actual = None
            if planned < today and rnd.random() < 0.82:
                actual = (planned + timedelta(days=rnd.choice([0, 0, 1, 2]))).isoformat()
            cur.execute("INSERT INTO fms_tasks VALUES (?,?,?,?,?,?,?,?)",
                        (task_id, order_no, process, step, doer, hod, planned.isoformat(), actual))
    con.commit()
    con.close()


if __name__ == "__main__":
    build(force=True)
    print(f"Sample warehouse written to {WAREHOUSE_DB}")
