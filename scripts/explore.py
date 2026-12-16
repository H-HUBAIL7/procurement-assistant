import pandas as pd
import duckdb

df = pd.read_csv("data/dataset.csv", low_memory=False)

#print(df.shape)                      # (rows, columns)
#print(df.columns.tolist())           # every column name
#print(df.dtypes)                     # the type pandas guessed for each column
#print(df.head(3).T)                  # first 3 rows, transposed so it's readable
#print(df.isna().sum().sort_values(ascending=False))  # missing values per column
#print(df["Total Price"].head(5))
#print(duckdb.sql("""SELECT "Department Name", "Item Name", "Quantity", "Total Price"
#FROM df
#ORDER BY "Total Price" DESC 
#limit 10""").df())
print(duckdb.sql("""
    SELECT COUNT(*) AS orders
    FROM (
        SELECT DISTINCT "Department Name", "Purchase Order Number"
        FROM df
        WHERE "Creation Date" LIKE '01/%/2014'
    )
""").df())
