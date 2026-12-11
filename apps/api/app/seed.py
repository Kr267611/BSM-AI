"""Builds a sample warehouse (Postgres schema `warehouse`) shaped like BSM's ERP + FMS data.

This is fake data so the agent can be built and tested before the real
ERP export is connected. Later the sync jobs fill the same tables, and the
SQL tools stay the same.
"""

import random
from datetime import date, timedelta

from . import db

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


DDL = """
CREATE SCHEMA IF NOT EXISTS warehouse;
CREATE TABLE warehouse.parties (party_id INTEGER PRIMARY KEY, name TEXT, city TEXT, type TEXT, salesman TEXT);
CREATE TABLE warehouse.purchase_orders (po_no TEXT PRIMARY KEY, po_date DATE, supplier_id INTEGER, status TEXT);
CREATE TABLE warehouse.po_lines (line_id INTEGER PRIMARY KEY, po_no TEXT, item TEXT, qty NUMERIC(12,2),
    rate NUMERIC(12,2), value NUMERIC(14,2), quotation_no TEXT, indent_no TEXT, rate_list_id TEXT);
CREATE TABLE warehouse.invoices (invoice_no TEXT PRIMARY KEY, customer_id INTEGER, invoice_date DATE, due_date DATE,
    amount NUMERIC(14,2), paid NUMERIC(14,2));
CREATE TABLE warehouse.fms_tasks (task_id INTEGER PRIMARY KEY, order_no TEXT, process TEXT, step TEXT, doer TEXT,
    hod TEXT, planned_date DATE, actual_date DATE);
"""


def build(force: bool = False) -> None:
    """Create and fill the sample warehouse once (or again with force=True)."""
    with db.connection() as con:
        exists = con.execute("SELECT to_regclass('warehouse.parties') AS t").fetchone()["t"]
        if exists and not force:
            return
        con.execute("DROP SCHEMA IF EXISTS warehouse CASCADE")
        con.execute(DDL)
        _fill(con.cursor())


def _fill(cur) -> None:
    rnd = random.Random(42)
    today = date.today()
    pid = 0
    supplier_ids, customer_ids = [], []
    for name in SUPPLIERS:
        pid += 1
        supplier_ids.append(pid)
        cur.execute("INSERT INTO warehouse.parties VALUES (%s,%s,%s,%s,%s)", (pid, name, "Surat", "supplier", None))
    for name in CUSTOMERS:
        pid += 1
        customer_ids.append(pid)
        cur.execute("INSERT INTO warehouse.parties VALUES (%s,%s,%s,%s,%s)", (pid, name, rnd.choice(CITIES), "customer", rnd.choice(SALESMEN)))

    line_id = 0
    for n in range(1, 241):
        po_no = f"PO-{2300 + n}"
        po_date = today - timedelta(days=rnd.randint(1, 240))
        cur.execute("INSERT INTO warehouse.purchase_orders VALUES (%s,%s,%s,%s)",
                    (po_no, po_date, rnd.choice(supplier_ids), rnd.choice(["Open", "Closed", "Closed", "Partial"])))
        for _ in range(rnd.randint(2, 8)):
            line_id += 1
            qty = rnd.randint(10, 900)
            rate = round(rnd.uniform(40, 420), 2)
            r = rnd.random()
            quotation = f"QT-{rnd.randint(1000, 9999)}" if r < 0.80 else None
            indent = f"IND-{rnd.randint(100, 999)}" if 0.80 <= r < 0.90 else None
            rate_list = f"RL-{rnd.randint(10, 99)}" if 0.85 <= r < 0.90 else None
            cur.execute("INSERT INTO warehouse.po_lines VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (line_id, po_no, rnd.choice(ITEMS), qty, rate, round(qty * rate, 2), quotation, indent, rate_list))

    for n in range(1, 401):
        inv_date = today - timedelta(days=rnd.randint(5, 260))
        amount = round(rnd.uniform(20_000, 900_000), 2)
        paid = amount if rnd.random() < 0.55 else round(amount * rnd.choice([0, 0, 0.3, 0.5]), 2)
        cur.execute("INSERT INTO warehouse.invoices VALUES (%s,%s,%s,%s,%s,%s)",
                    (f"INV-{5000 + n}", rnd.choice(customer_ids), inv_date,
                     inv_date + timedelta(days=45), amount, paid))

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
                actual = planned + timedelta(days=rnd.choice([0, 0, 1, 2]))
            cur.execute("INSERT INTO warehouse.fms_tasks VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                        (task_id, order_no, process, step, doer, hod, planned, actual))


if __name__ == "__main__":
    build(force=True)
    print("Sample warehouse rebuilt in schema 'warehouse'")
