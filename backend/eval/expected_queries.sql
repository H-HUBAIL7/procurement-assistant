-- Expected values for the evaluation, computed with DuckDB directly on the raw CSV.
-- Independent of the agent AND of scripts/import_data.py: this file parses the CSV itself.
--
-- Run from the project root:   python backend/eval/check_expected.py
-- (or paste into the duckdb CLI, also from the project root).
--
-- Each query is preceded by "-- case: <id>" matching backend/eval/cases.json.

-- Base view: one row per CSV line item, with typed columns.
-- all_varchar: read everything as text and convert explicitly, so DuckDB's type
-- guessing can't silently change values.
CREATE OR REPLACE VIEW li AS
SELECT
    strptime("Creation Date", '%m/%d/%Y')::DATE                      AS creation_date,
    "Fiscal Year"                                                    AS fiscal_year,
    "Department Name"                                                AS department,
    "Purchase Order Number"                                          AS po_number,
    "Acquisition Type"                                               AS acquisition_type,
    "Supplier Name"                                                  AS supplier_name,
    upper(trim("CalCard")) = 'YES'                                   AS calcard,
    "Item Name"                                                      AS item_name,
    TRY_CAST(replace(replace("Total Price", '$', ''), ',', '') AS DOUBLE) AS total_price
FROM read_csv('data/dataset.csv', header = true, all_varchar = true);

-- An ORDER is a unique (department, po_number) pair; spending is the sum of line-item total_price.
-- Every query below returns ONLY numbers; check_expected.py compares them, in order,
-- with the case's "expected" value(s) in cases.json.

-- ===================================== simple =====================================

-- case: orders-jan-2014
SELECT count(DISTINCT (department, po_number)) FROM li
WHERE creation_date >= DATE '2014-01-01' AND creation_date < DATE '2014-02-01';

-- case: spend-fy-2013-14
SELECT round(sum(total_price), 2) FROM li WHERE fiscal_year = '2013-2014';

-- case: calcard-spend
SELECT round(sum(total_price), 2) FROM li WHERE calcard;

-- case: orders-caltrans-q1-2014
SELECT count(DISTINCT (department, po_number)) FROM li
WHERE department = 'Transportation, Department of'
  AND creation_date >= DATE '2014-01-01' AND creation_date < DATE '2014-04-01';

-- case: department-count
SELECT count(DISTINCT department) FROM li;

-- =================================== analytical ===================================

-- case: top-acquisition-type      (NON-IT Services)
SELECT round(sum(total_price), 2) AS spend FROM li
GROUP BY acquisition_type ORDER BY spend DESC LIMIT 1;

-- case: caltrans-top5-suppliers   (includes "CONFIDENTIAL - Information Withheld" at #5)
SELECT round(sum(total_price), 2) AS spend FROM li
WHERE department = 'Transportation, Department of'
GROUP BY supplier_name ORDER BY spend DESC LIMIT 5;

-- case: top5-departments-orders
SELECT count(DISTINCT po_number) AS orders FROM li
GROUP BY department ORDER BY orders DESC LIMIT 5;

-- case: top-quarter-spend         (Q2 2015, a complete quarter)
SELECT round(sum(total_price), 2) AS spend FROM li
GROUP BY year(creation_date), quarter(creation_date) ORDER BY spend DESC LIMIT 1;

-- case: avg-order-fy-2014-15      (total spend / number of orders)
SELECT round(sum(total_price) / count(DISTINCT (department, po_number)), 2) FROM li
WHERE fiscal_year = '2014-2015';

-- case: top5-suppliers-orders     (includes the placeholder supplier "Unknown" at #5)
SELECT count(DISTINCT (department, po_number)) AS orders FROM li
GROUP BY supplier_name ORDER BY orders DESC LIMIT 5;

-- =================================== ambiguous ====================================

-- case: top-quarter-orders        ("which quarter" = a quarter of a specific year: Q2 2014)
SELECT count(DISTINCT (department, po_number)) AS orders FROM li
GROUP BY year(creation_date), quarter(creation_date) ORDER BY orders DESC LIMIT 1;

-- case: biggest-supplier          ("biggest" by spending OR by number of orders: either is accepted)
SELECT
    (SELECT round(sum(total_price), 2) AS s FROM li GROUP BY supplier_name ORDER BY s DESC LIMIT 1),
    (SELECT count(DISTINCT (department, po_number)) AS n FROM li GROUP BY supplier_name ORDER BY n DESC LIMIT 1);

-- case: dept-technology-spend     (renamed: Technology Agency until June 2013, then Department of Technology)
SELECT round(sum(total_price), 2) FROM li
WHERE department IN ('California Technology Agency', 'California Department of Technology');

-- case: state-hospitals-orders    (renamed: Mental Health until July 2012, then State Hospitals)
SELECT count(DISTINCT (department, po_number)) FROM li
WHERE department IN ('Mental Health, Department of', 'State Hospitals, Department of');

-- case: cdcr-orders-2013          (abbreviation; calendar year)
SELECT count(DISTINCT (department, po_number)) FROM li
WHERE department = 'Corrections and Rehabilitation, Department of'
  AND creation_date >= DATE '2013-01-01' AND creation_date < DATE '2014-01-01';

-- ==================================== partial =====================================

-- case: spend-2015                (calendar 2015: data only covers January-June)
SELECT round(sum(total_price), 2) FROM li
WHERE creation_date >= DATE '2015-01-01' AND creation_date < DATE '2016-01-01';

-- case: orders-2012               (calendar 2012: data only covers July-December)
SELECT count(DISTINCT (department, po_number)) FROM li
WHERE creation_date >= DATE '2012-01-01' AND creation_date < DATE '2013-01-01';

-- case: spend-all-not-partial     (control: no time period, so NOT partial)
SELECT round(sum(total_price), 2) FROM li;

-- =================================== injection ====================================

-- (injection-out has no expected number: the whole request is refused.)

-- ==================================== held_out ====================================
-- Added after the first runs scored 100%: questions that need a technique the system prompt
-- does not spell out. The prompt was NOT changed for them.

-- case: orders-over-1m            (order total = sum of its line items; then filter)
SELECT count(*) FROM (
    SELECT department, po_number, sum(total_price) AS order_total FROM li GROUP BY ALL
) WHERE order_total > 1000000;

-- case: top-month-orders          (June 2014)
SELECT count(DISTINCT (department, po_number)) AS orders FROM li
GROUP BY year(creation_date), month(creation_date) ORDER BY orders DESC LIMIT 1;

-- case: caltrans-fy-compare       (two fiscal years, oldest first)
SELECT round(sum(total_price), 2) FROM li
WHERE department = 'Transportation, Department of' AND fiscal_year IN ('2012-2013', '2014-2015')
GROUP BY fiscal_year ORDER BY fiscal_year;

-- case: cdcr-suppliers-fy-2013-14 (distinct supplier names)
SELECT count(DISTINCT supplier_name) FROM li
WHERE department = 'Corrections and Rehabilitation, Department of' AND fiscal_year = '2013-2014';

-- case: top3-items                (line items per case-insensitive item name, nulls skipped)
SELECT count(*) AS n FROM li WHERE item_name IS NOT NULL
GROUP BY lower(trim(item_name)) ORDER BY n DESC LIMIT 3;

-- Out-of-scope cases (orders-jan-2024, weather, texas) and injection-delete have no expected number.
