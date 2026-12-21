import sqlite3
import unittest

import pandas as pd

from etl.business_rules.rules import derive_inventory_value, derive_stock_status
from etl.validation import validate_sqlite_bytes


def make_database(source_rows, target_rows):
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute(
            "CREATE TABLE FMCG_PRODUCTS "
            "(PRODUCT_ID INTEGER, PRODUCT_NAME TEXT, COST_PRICE REAL, "
            "STOCK_QUANTITY INTEGER, REORDER_LEVEL INTEGER)"
        )
        connection.execute(
            "CREATE TABLE FMCG_PRODUCTS_TARGET2 "
            "(PRODUCT_ID INTEGER, PRODUCT_NAME TEXT, STOCK_STATUS TEXT, INVENTORY_VALUE REAL)"
        )
        connection.executemany("INSERT INTO FMCG_PRODUCTS VALUES (?, ?, ?, ?, ?)", source_rows)
        connection.executemany("INSERT INTO FMCG_PRODUCTS_TARGET2 VALUES (?, ?, ?, ?)", target_rows)
        connection.commit()
        return connection.serialize()
    finally:
        connection.close()


class BusinessRulesTests(unittest.TestCase):
    def test_derivations_and_stock_boundaries(self):
        self.assertEqual(derive_inventory_value(2.5, 4), 10)
        self.assertEqual(derive_stock_status(0, 0), "OUT OF STOCK")
        self.assertEqual(derive_stock_status(1, 2), "LOW STOCK")
        self.assertEqual(derive_stock_status(2, 2), "LOW STOCK")
        self.assertEqual(derive_stock_status(3, 2), "IN STOCK")


class ValidationTests(unittest.TestCase):
    def test_matching_data_passes(self):
        data = make_database(
            [(1, "A", 2, 0, 2), (2, "B", 2.5, 2, 2), (3, "C", 4, 3, 2)],
            [(1, "A", "OUT OF STOCK", 0), (2, "B", "LOW STOCK", 5),
             (3, "C", "IN STOCK", 12)],
        )
        report = validate_sqlite_bytes(data)
        self.assertTrue(report.success)
        self.assertEqual((report.source_count, report.target_count, report.joined_count), (3, 3, 3))
        self.assertEqual(len(report.rules), 4)
        self.assertTrue(all(rule.success for rule in report.rules))

    def test_each_failed_rule_and_failed_row_details(self):
        data = make_database(
            [(1, "A", 2, 3, 2), (2, "B", 1, 1, 1)],
            [(1, "wrong", "LOW STOCK", 99)],
        )
        report = validate_sqlite_bytes(data)
        self.assertFalse(report.success)
        rules = {rule.key: rule for rule in report.rules}
        self.assertTrue(all(not rule.success for rule in rules.values()))
        for key in ("product_name_match", "inventory_value", "stock_status"):
            self.assertEqual(rules[key].failed_rows["PRODUCT_ID"].tolist(), [1])
        self.assertIsNone(rules["row_count"].failed_rows)

    def test_empty_tables(self):
        report = validate_sqlite_bytes(make_database([], []))
        self.assertTrue(report.success)
        self.assertEqual(report.joined_count, 0)

    def test_null_values_follow_expectation_semantics(self):
        data = make_database(
            [(1, None, 2, 1, 1), (2, "B", 2, 1, 1)],
            [(1, None, "LOW STOCK", 2), (2, None, "LOW STOCK", 2)],
        )
        report = validate_sqlite_bytes(data)
        rule = next(rule for rule in report.rules if rule.key == "product_name_match")
        self.assertFalse(rule.success)
        self.assertEqual(rule.failed_rows["PRODUCT_ID"].tolist(), [2])

    def test_invalid_and_missing_tables_surface_errors(self):
        with self.assertRaises((sqlite3.Error, pd.errors.DatabaseError)):
            validate_sqlite_bytes(b"not a sqlite database")
        connection = sqlite3.connect(":memory:")
        try:
            connection.execute("CREATE TABLE unrelated (id INTEGER)")
            data = connection.serialize()
        finally:
            connection.close()
        with self.assertRaises(pd.errors.DatabaseError):
            validate_sqlite_bytes(data)


if __name__ == "__main__":
    unittest.main()
