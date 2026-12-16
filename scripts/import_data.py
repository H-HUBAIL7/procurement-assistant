"""Load the California procurement CSV into MongoDB as clean line-item documents."""
import os

import pandas as pd
from dotenv import load_dotenv
from pymongo import ASCENDING, MongoClient

load_dotenv("backend/.env")            # run from the project root

CSV_PATH = "data/dataset.csv"          # same path you used in explore.py
# The import WRITES (drops and refills the collection), so it needs an admin user. The backend
# itself uses MONGO_URI, which should be a read-only user. Without auth, both are the same URI.
MONGO_URI = os.getenv("MONGO_ADMIN_URI") or os.getenv("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = os.getenv("DB_NAME", "procurement")
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "purchases")

# CSV column -> MongoDB field. Columns not listed here are dropped.
RENAME = {
    "Creation Date": "creation_date",
    "Purchase Date": "purchase_date",
    "Fiscal Year": "fiscal_year",
    "Department Name": "department",
    "Purchase Order Number": "po_number",
    "Acquisition Type": "acquisition_type",
    "Acquisition Method": "acquisition_method",
    "Supplier Code": "supplier_code",
    "Supplier Name": "supplier_name",
    "Supplier Zip Code": "supplier_zip",
    "CalCard": "calcard",
    "Item Name": "item_name",
    "Item Description": "item_description",
    "Quantity": "quantity",
    "Unit Price": "unit_price",
    "Total Price": "total_price",
    "Normalized UNSPSC": "unspsc",
    "Commodity Title": "commodity_title",
    "Class Title": "class_title",
    "Family Title": "family_title",
    "Segment Title": "segment_title",
}


def parse_money(series: pd.Series) -> pd.Series:
    """'$6,080.26' -> 6080.26. Anything unparseable becomes NaN."""
    cleaned = series.str.replace(r"[$,]", "", regex=True)
    return pd.to_numeric(cleaned, errors="coerce")


def parse_date(series: pd.Series) -> pd.Series:
    """'08/27/2013' -> real datetime. Anything unparseable becomes NaT."""
    return pd.to_datetime(series, format="%m/%d/%Y", errors="coerce")


def report_lost_values(raw: pd.Series, converted: pd.Series, name: str) -> None:
    """Coerce-then-check: count values that existed before conversion but not after."""
    lost = (raw.notna() & converted.isna()).sum()
    print(f"  {name}: {lost} values could not be converted")


def clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df[list(RENAME)].rename(columns=RENAME)

    for col in ["unit_price", "total_price"]:
        raw = df[col]
        df[col] = parse_money(raw)
        report_lost_values(raw, df[col], col)

    for col in ["creation_date", "purchase_date"]:
        raw = df[col]
        df[col] = parse_date(raw)
        report_lost_values(raw, df[col], col)

    df["calcard"] = df["calcard"].str.strip().str.upper().eq("YES")

    # IDs, not quantities: 1740272.0 -> "1740272"
    for col in ["supplier_code", "unspsc"]:
        df[col] = df[col].astype("Int64").astype("string")

    return df


def to_mongo_records(df: pd.DataFrame) -> list[dict]:
    """pandas NaN/NaT/NA -> Python None, which MongoDB stores as null."""
    return df.astype(object).where(df.notna(), None).to_dict("records")


def main() -> None:
    print("Loading CSV...")
    df = pd.read_csv(CSV_PATH, low_memory=False)

    print("Cleaning...")
    df = clean(df)

    client = MongoClient(MONGO_URI)
    collection = client[DB_NAME][COLLECTION_NAME]

    print("Replacing collection...")
    collection.drop()                                  # makes the script safe to re-run
    collection.insert_many(to_mongo_records(df))

    for field in ["creation_date", "department", "po_number", "supplier_name"]:
        collection.create_index([(field, ASCENDING)])

    print("Verifying...")
    summary = next(collection.aggregate([
        {"$group": {
            "_id": None,
            "docs": {"$sum": 1},
            "total_spend": {"$sum": "$total_price"},
            "first_date": {"$min": "$creation_date"},
            "last_date": {"$max": "$creation_date"},
        }}
    ]))
    print(f"  documents in MongoDB: {summary['docs']:,}  (CSV rows: {len(df):,})")
    print(f"  total spend in MongoDB: {summary['total_spend']:,.2f}")
    print(f"  total spend in pandas:  {df['total_price'].sum():,.2f}")
    print(f"  date range: {summary['first_date']} -> {summary['last_date']}")

    client.close()


if __name__ == "__main__":
    main()