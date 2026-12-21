import great_expectations as gx
import pandas as pd


EXPECTED_INVENTORY_VALUE_COLUMN = "EXPECTED_INVENTORY_VALUE"
EXPECTED_STOCK_STATUS_COLUMN = "EXPECTED_STOCK_STATUS"

BUSINESS_RULES = {
    "product_name_match": "Target PRODUCT_NAME must exactly match source PRODUCT_NAME.",
    "inventory_value": "INVENTORY_VALUE must equal COST_PRICE * STOCK_QUANTITY.",
    "stock_status": (
        "STOCK_STATUS must be OUT OF STOCK when STOCK_QUANTITY = 0; "
        "otherwise LOW STOCK when STOCK_QUANTITY <= REORDER_LEVEL; "
        "otherwise IN STOCK."
    ),
    "row_count": "Joined row count must equal source row count.",
}

# Each pair is also used to display the corresponding failed rows.
COLUMN_PAIRS = {
    "product_name_match": ("PRODUCT_NAME_SRC", "PRODUCT_NAME_TGT"),
    "inventory_value": (EXPECTED_INVENTORY_VALUE_COLUMN, "INVENTORY_VALUE"),
    "stock_status": (EXPECTED_STOCK_STATUS_COLUMN, "STOCK_STATUS"),
}


def derive_inventory_value(cost_price, stock_quantity):
    return cost_price * stock_quantity


def derive_stock_status(stock_quantity, reorder_level):
    if stock_quantity == 0:
        return "OUT OF STOCK"
    if stock_quantity <= reorder_level:
        return "LOW STOCK"
    return "IN STOCK"


def add_expected_values(frame: pd.DataFrame) -> None:
    frame[EXPECTED_INVENTORY_VALUE_COLUMN] = derive_inventory_value(
        frame["COST_PRICE"], frame["STOCK_QUANTITY"]
    )
    frame[EXPECTED_STOCK_STATUS_COLUMN] = pd.Series(
        (
            derive_stock_status(stock, reorder)
            for stock, reorder in zip(frame["STOCK_QUANTITY"], frame["REORDER_LEVEL"])
        ),
        index=frame.index,
        dtype="object",
    )


def create_expectations(source_count: int):
    expectations = [
        gx.expectations.ExpectColumnPairValuesToBeEqual(
            column_A=expected,
            column_B=actual,
            meta={"business_rule": BUSINESS_RULES[key], "rule_key": key},
        )
        for key, (expected, actual) in COLUMN_PAIRS.items()
    ]
    expectations.append(
        gx.expectations.ExpectTableRowCountToEqual(
            value=source_count,
            meta={"business_rule": BUSINESS_RULES["row_count"], "rule_key": "row_count"},
        )
    )
    return expectations
