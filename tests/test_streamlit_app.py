import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


class StreamlitAppTests(unittest.TestCase):
    def app(self):
        app_path = Path(__file__).resolve().parent.parent / "streamlit_app.py"
        return AppTest.from_file(str(app_path))

    def test_initial_page(self):
        app = self.app().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, "Snowflake ETL Validation")
        self.assertIn("Configure the [snowflake] secrets", app.info[0].value)

    def test_select_and_validate(self):
        from etl.snowflake_validation import ComparisonReport

        class FakeConnection:
            def close(self):
                pass

        report = ComparisonReport(2, 2, 0, 0, 0, 0, 0, 0, (0,))
        app = self.app()
        app.secrets["snowflake"] = {"account": "example"}
        with (
            patch("etl.snowflake_validation.connect_snowflake", return_value=FakeConnection()),
            patch("etl.snowflake_validation.list_databases", return_value=["DB"]),
            patch("etl.snowflake_validation.list_schemas", return_value=["SCHEMA"]),
            patch("etl.snowflake_validation.list_tables", return_value=["SOURCE", "TARGET"]),
            patch("etl.snowflake_validation.list_columns", return_value=["ID", "VALUE"]),
            patch("etl.snowflake_validation.run_comparison", return_value=report) as run,
        ):
            app.run()
            app.selectbox(key="database").select("DB").run()
            app.selectbox(key="schema").select("SCHEMA").run()
            app.selectbox(key="source_table").select("SOURCE").run()
            app.selectbox(key="target_table").select("TARGET").run()
            app.selectbox(key="source_key").select("ID").run()
            app.selectbox(key="target_key").select("ID").run()
            app.multiselect(key="comparison_columns").select("VALUE").run()
            app.selectbox(key="target_column:VALUE").select("VALUE").run()
            app.button[-1].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.success[0].value, "All comparison rules passed.")
        self.assertEqual(run.call_args.args[1].columns[0].source, "VALUE")


if __name__ == "__main__":
    unittest.main()
