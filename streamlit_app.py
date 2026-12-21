from contextlib import closing

import snowflake.connector
import streamlit as st

from etl.business_rules.snowflake_rules import ColumnPair, ComparisonConfig
from etl.snowflake_validation import (
    connect_snowflake,
    list_columns,
    list_databases,
    list_schemas,
    list_tables,
    run_comparison,
)


def select_available(label, options, key):
    if st.session_state.get(key) not in options:
        if st.session_state.get(key) is not None:
            st.warning(f"The previously selected {label.lower()} is not available.")
        st.session_state[key] = None
    return st.selectbox(label, options, index=None, key=key, placeholder="Select an option")


def load_config(config):
    for field in ("database", "schema", "source_table", "target_table", "source_key", "target_key"):
        st.session_state[field] = getattr(config, field)
    st.session_state["comparison_columns"] = [pair.source for pair in config.columns]
    for pair in config.columns:
        st.session_state[f"target_column:{pair.source}"] = pair.target


def show_report(report, config):
    if report.success:
        st.success("All comparison rules passed.")
    else:
        st.error("One or more comparison rules failed or could not be evaluated.")
    source, target = st.columns(2)
    source.metric("Source rows", report.source_rows)
    target.metric("Target rows", report.target_rows)
    st.write(f"**{'PASS' if report.source_rows == report.target_rows else 'FAIL'}** - Row counts match")
    st.write(
        f"**{'PASS' if report.keys_valid else 'FAIL'}** - Keys are non-null and unique. "
        f"Source: {report.source_null_keys} null, {report.source_duplicate_keys} duplicate rows; "
        f"target: {report.target_null_keys} null, {report.target_duplicate_keys} duplicate rows."
    )
    if not report.keys_valid:
        st.warning("Row and column comparisons were skipped because the join keys are not unique and non-null.")
        return
    keys_match = report.missing_source == 0 and report.missing_target == 0
    st.write(
        f"**{'PASS' if keys_match else 'FAIL'}** - Keys match: "
        f"{report.missing_source} missing from source, {report.missing_target} missing from target."
    )
    for pair, count in zip(config.columns, report.mismatches):
        st.write(
            f"**{'PASS' if count == 0 else 'FAIL'}** - "
            f"`{pair.source}` vs `{pair.target}`: {count} mismatched rows."
        )


def main():
    st.set_page_config(page_title="Snowflake ETL Validation", layout="wide")
    st.title("Snowflake ETL Validation")
    st.write("Compare row counts, join keys, and selected columns between Snowflake tables or views.")
    st.caption("Queries are read-only. Results reflect the data visible to the configured Snowflake role.")

    try:
        settings = st.secrets.get("snowflake")
    except FileNotFoundError:
        settings = None
    if settings is None:
        st.info("Configure the [snowflake] secrets before connecting. See the README for setup.")
        return

    uploaded = st.file_uploader("Load a saved rule configuration", type=["json"])
    if uploaded is not None and st.button("Load configuration"):
        if uploaded.size > 1_000_000:
            st.error("Configuration files must be no larger than 1 MB.")
            return
        try:
            config = ComparisonConfig.from_json(uploaded.getvalue())
        except ValueError as exc:
            st.error(f"Invalid configuration: {exc}")
            return
        load_config(config)
        st.success("Configuration loaded. Confirm the selected objects and rules below.")

    try:
        with closing(connect_snowflake(dict(settings))) as connection:
            database = select_available("Database", list_databases(connection), "database")
            if not database:
                return
            schema = select_available("Schema", list_schemas(connection, database), "schema")
            if not schema:
                return
            tables = list_tables(connection, database, schema)
            source_table = select_available("Source table or view", tables, "source_table")
            target_table = select_available("Target table or view", tables, "target_table")
            if not source_table or not target_table:
                return
            source_columns = list_columns(connection, database, schema, source_table)
            target_columns = list_columns(connection, database, schema, target_table)
            source_key = select_available("Source join key", source_columns, "source_key")
            target_key = select_available("Target join key", target_columns, "target_key")
            prior_columns = st.session_state.get("comparison_columns", [])
            if any(column not in source_columns for column in prior_columns):
                st.warning("Some previously selected comparison columns are not available.")
                st.session_state["comparison_columns"] = [
                    column for column in prior_columns if column in source_columns
                ]
            selected_columns = st.multiselect(
                "Source columns to compare", source_columns, key="comparison_columns"
            )
            pairs = []
            for column in selected_columns:
                target = select_available(
                    f"Target column for {column}", target_columns, f"target_column:{column}"
                )
                if target:
                    pairs.append(ColumnPair(column, target))
            if not source_key or not target_key or not selected_columns or len(pairs) != len(selected_columns):
                st.info("Select join keys and at least one source/target column pair.")
                return
            config = ComparisonConfig(database, schema, source_table, target_table,
                                      source_key, target_key, tuple(pairs))
            st.download_button(
                "Download rule configuration",
                data=config.to_json(),
                file_name="snowflake_rules.json",
                mime="application/json",
            )
            if st.button("Run validation", type="primary"):
                with st.spinner("Running read-only Snowflake queries..."):
                    report = run_comparison(connection, config)
                show_report(report, config)
    except ValueError as exc:
        st.error(f"Configuration error: {exc}")
    except snowflake.connector.Error as exc:
        st.error(f"Snowflake request failed: {exc}")


main()
