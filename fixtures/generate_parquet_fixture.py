from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq

table = pa.table(
    {
        "orderNumber": ["ORD-2026-009100", "ORD-2026-009101"],
        "customerAccountNumber": ["CUST-44210", "CUST-44211"],
        "orderStatus": ["CONFIRMED", "SHIPPED"],
        "orderChannel": ["WEB", "MOBILE_APP"],
        "currencyCode": ["USD", "USD"],
        "orderTotalAmount": [845.50, 320.00],
        "taxAmount": [68.25, 25.60],
        "quantityOrdered": [3, 1],
        "isPriorityShipment": [True, False],
    }
)

out = Path(__file__).parent / "sample_orders.parquet"
pq.write_table(table, out)
print(f"Wrote {out}")
