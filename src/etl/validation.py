from dataclasses import dataclass
import sqlite3

import great_expectations as gx
import pandas as pd

from etl.business_rules.rules import COLUMN_PAIRS, add_expected_values, create_expectations


SOURCE_QUERY = """
    SELECT PRODUCT_ID, PRODUCT_NAME, COST_PRICE, STOCK_QUANTITY, REORDER_LEVEL
    FROM FMCG_PRODUCTS
"""
TARGET_QUERY = """
    SELECT PRODUCT_ID, PRODUCT_NAME, STOCK_STATUS, INVENTORY_VALUE
    FROM FMCG_PRODUCTS_TARGET2
"""


@dataclass
class RuleResult:
    key: str
    description: str
    success: bool
    failed_rows: pd.DataFrame | None = None


@dataclass
class ValidationReport:
    source_count: int
    target_count: int
    joined_count: int
    success: bool
    rules: list[RuleResult]


def validate_connection(connection: sqlite3.Connection) -> ValidationReport:
    source = pd.read_sql_query(SOURCE_QUERY, connection)
    target = pd.read_sql_query(TARGET_QUERY, connection)
    merged = pd.merge(source, target, on="PRODUCT_ID", suffixes=("_SRC", "_TGT"))
    add_expected_values(merged)

    context = gx.get_context(mode="ephemeral")
    datasource = context.data_sources.add_pandas(name="comparison_source")
    asset = datasource.add_dataframe_asset(name="comparison_asset")
    batch = asset.add_batch_definition_whole_dataframe("comparison_batch")
    suite = context.suites.add(gx.ExpectationSuite(name="comparison_suite"))
    for expectation in create_expectations(len(source)):
        suite.add_expectation(expectation)
    definition = context.validation_definitions.add(
        gx.ValidationDefinition(name="comparison", data=batch, suite=suite)
    )
    results = definition.run(batch_parameters={"dataframe": merged})

    rules = []
    for result in results.results:
        meta = result.expectation_config.meta
        key = meta["rule_key"]
        failed_rows = None
        if key in COLUMN_PAIRS:
            left, right = COLUMN_PAIRS[key]
            # Great Expectations ignores rows where both values are missing.
            unequal = merged[left].ne(merged[right]).fillna(True)
            unequal &= ~(merged[left].isna() & merged[right].isna())
            failed_rows = merged.loc[unequal, ["PRODUCT_ID", left, right]].copy()
        rules.append(RuleResult(key, meta["business_rule"], result.success, failed_rows))

    return ValidationReport(len(source), len(target), len(merged), results.success, rules)


def validate_sqlite_bytes(data: bytes) -> ValidationReport:
    if not data:
        raise ValueError("The uploaded database is empty.")
    connection = sqlite3.connect(":memory:")
    try:
        connection.deserialize(data)
        connection.execute("PRAGMA query_only = ON")
        return validate_connection(connection)
    finally:
        connection.close()
