"""Reproduce every number in the frontend's right-hand insight panel (frontend/index.html).

The panel's numbers are a static snapshot: the dataset never changes, so they are computed once
here instead of on every page load. Only the record count is live (GET /api/health).
Computed with DuckDB directly on the raw CSV, independent of MongoDB and the import script.

Run from the project root:   python scripts/panel_stats.py
"""
import duckdb

con = duckdb.connect()
con.execute("""
    CREATE VIEW li AS
    SELECT strptime("Creation Date", '%m/%d/%Y')::DATE AS creation_date,
           "Fiscal Year" AS fiscal_year,
           "Department Name" AS department,
           "Purchase Order Number" AS po_number,
           "Supplier Name" AS supplier_name,
           TRY_CAST(replace(replace("Total Price", '$', ''), ',', '') AS DOUBLE) AS total_price
    FROM read_csv('data/dataset.csv', header = true, all_varchar = true)
""")

first, last, orders, departments, suppliers, records = con.execute("""
    SELECT min(creation_date), max(creation_date), count(DISTINCT (department, po_number)),
           count(DISTINCT department), count(DISTINCT supplier_name), count(*)
    FROM li
""").fetchone()
print("Dataset status card")
print(f"  Records (live in the page):  {records:,}")
print(f"  Coverage:     {first:%b %Y} – {last:%b %Y}   ({first} to {last})")
print(f"  Orders:       {orders:,}   (unique department + PO number)")
print(f"  Departments:  {departments:,}")
print(f"  Suppliers:    {suppliers:,}   (distinct supplier names)")

quarters = con.execute("""
    SELECT year(creation_date) AS y, quarter(creation_date) AS q,
           count(DISTINCT (department, po_number)) AS n
    FROM li GROUP BY ALL ORDER BY y, q
""").fetchall()
peak = max(n for _, _, n in quarters)
print("\nOrders per quarter (SVG bars: height = n / max x 72, y = 72 - height; Q2 = is-peak)")
for y, q, n in quarters:
    h = n / peak * 72
    print(f"  Q{q} {y}: {n:>6,}   height {h:4.1f}  y {72 - h:4.1f}" + ("   peak" if q == 2 else ""))

years = con.execute("""
    SELECT fiscal_year, sum(total_price) FROM li GROUP BY 1 ORDER BY 1
""").fetchall()
top = max(s for _, s in years)
print("\nSpend by fiscal year (bar width = spend / max)")
for fy, s in years:
    print(f"  {fy}: ${s / 1e9:.1f}B   width {s / top * 100:.1f}%")
