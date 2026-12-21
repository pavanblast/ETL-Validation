import unittest
from unittest.mock import Mock, patch

from etl.business_rules.snowflake_rules import (
    ColumnPair,
    ComparisonConfig,
    comparison_query,
    key_statistics_query,
    quote_identifier,
)
from etl.snowflake_validation import connect_snowflake, list_tables, run_comparison


class FakeCursor:
    def __init__(self, rows):
        self.rows = iter(rows)
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def execute(self, query):
        self.queries.append(query)

    def fetchone(self):
        return next(self.rows)


class SnowflakeRuleTests(unittest.TestCase):
    def setUp(self):
        self.config = ComparisonConfig("DB", "SCHEMA", "SRC", "TGT", "ID", "ID",
                                       (ColumnPair("NAME", "NAME"),))

    def test_round_trip_config_and_invalid_input(self):
        self.assertEqual(ComparisonConfig.from_json(self.config.to_json()), self.config)
        for invalid in ("{}", "[]", '{"version":true}', b"\xff", "{", self.config.to_json().replace('"version": 1', '"version": 2')):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ComparisonConfig.from_json(invalid)
        with self.assertRaises(ValueError):
            ComparisonConfig("DB", "SCHEMA", "SRC", "TGT", "ID", "ID", ())

    def test_identifiers_are_quoted_in_queries(self):
        dangerous = 'x"; DROP TABLE "Y'
        config = ComparisonConfig("D", "S", dangerous, "T", "K", "K",
                                  (ColumnPair(dangerous, "T"),))
        escaped = '"x""; DROP TABLE ""Y"'
        self.assertEqual(quote_identifier(dangerous), escaped)
        self.assertIn(escaped, key_statistics_query(config, dangerous, "K"))
        self.assertIn(escaped, comparison_query(config))
        with self.assertRaises(ValueError):
            quote_identifier("bad\0name")

    def test_comparison_summary_and_missing_keys(self):
        cursor = FakeCursor([(3, 0, 0), (3, 0, 0), (1, 1, 1)])
        report = run_comparison(Mock(cursor=lambda: cursor), self.config)
        self.assertFalse(report.success)
        self.assertEqual((report.missing_source, report.missing_target, report.mismatches), (1, 1, (1,)))
        self.assertEqual(len(cursor.queries), 3)
        self.assertIn("IS DISTINCT FROM", cursor.queries[2])

    def test_invalid_key_skips_join(self):
        cursor = FakeCursor([(3, 1, 1), (3, 0, 0)])
        report = run_comparison(Mock(cursor=lambda: cursor), self.config)
        self.assertFalse(report.keys_valid)
        self.assertFalse(report.success)
        self.assertIsNone(report.mismatches)
        self.assertEqual(len(cursor.queries), 2)

    def test_empty_matching_tables_pass(self):
        cursor = FakeCursor([(0, 0, 0), (0, 0, 0), (0, 0, 0)])
        self.assertTrue(run_comparison(Mock(cursor=lambda: cursor), self.config).success)

    def test_list_tables_includes_views(self):
        with patch("etl.snowflake_validation._show_names", side_effect=[["T"], ["V", "T"]]) as show:
            self.assertEqual(list_tables(Mock(), "DB", "SCHEMA"), ["T", "V"])
        self.assertIn('"DB"."SCHEMA"', show.call_args_list[0].args[1])

    def test_missing_and_invalid_key_settings(self):
        with self.assertRaisesRegex(ValueError, "Missing Snowflake secrets"):
            connect_snowflake({})
        with self.assertRaisesRegex(ValueError, "Invalid Snowflake private key"):
            connect_snowflake({"account": "a", "user": "u", "warehouse": "w", "private_key": "bad"})


if __name__ == "__main__":
    unittest.main()
