# Snowflake ETL validation

The Streamlit app compares two Snowflake tables or views in the same database
and schema. Select the objects, a join key for each, and pairs of columns to
compare. The app checks row counts, non-null and unique keys, missing keys, and
values for matching keys. Two null column values are considered equal; a null
and a non-null value are different. If either key contains nulls or duplicates,
key and column comparisons are skipped rather than producing misleading results.

The app only issues read-only `SHOW`, `DESCRIBE`, and `SELECT` queries. The
service account needs permission to see the selected objects, query them, and
use the configured warehouse. Queries run in Snowflake and can incur warehouse
costs. Results may reflect different table snapshots if data changes during a
run; use stable data for a consistent comparison. Select columns with compatible
Snowflake types.

## Setup

Install Python 3.11 or newer and [uv](https://docs.astral.sh/uv/), then run:

```powershell
uv sync
uv run streamlit run .\streamlit_app.py
```

Configure a dedicated Snowflake service account with key-pair authentication.
Create `.streamlit\secrets.toml` locally, or set the same values in the app's
Streamlit Community Cloud secrets settings. Replace the placeholders; never
commit this file or share the private key in chat.

```toml
[snowflake]
account = "YOUR_ORGANIZATION-YOUR_ACCOUNT"
user = "YOUR_SERVICE_ACCOUNT"
warehouse = "YOUR_WAREHOUSE"
role = "YOUR_READ_ONLY_ROLE"
private_key = """
-----BEGIN PRIVATE KEY-----
YOUR_PRIVATE_KEY
-----END PRIVATE KEY-----
"""
# Set only if the private key is encrypted:
# private_key_passphrase = "YOUR_PASSPHRASE"
```

The account identifier is the Snowflake account identifier shown in Snowflake
account details, without `https://` or `.snowflakecomputing.com`. The key must
be a PEM-encoded PKCS#8 private key registered for the service user. Do not
use the PostgreSQL-compatible JDBC endpoint as the Snowflake account identifier.
Set the Snowflake role to one with the minimum required read-only privileges.

Download a rule configuration as JSON and upload it later to restore selections.
It contains object and column names but no credentials or table data. Keep it
appropriately protected; it is not saved to Snowflake or automatically persisted
by the application.

## Deploy to Streamlit Community Cloud

Push this project to an accessible GitHub repository, create an app in Streamlit
Community Cloud, and select `streamlit_app.py` as the entry point. Add the
`[snowflake]` secrets in the app settings. `requirements.txt` installs the
project and its dependencies. The cloud runtime must be permitted by your
Snowflake network policy and able to reach the account. Configure app access
before exposing the shared service-account connection or query results; the
app itself does not implement per-user authentication or authorization.

Business-rule configuration and SQL are in
`src/etl/business_rules/snowflake_rules.py`. The earlier SQLite CLI validator
remains available as `uv run python -m etl.validate path\to\database.db`.
Run checks with `uv run python -m unittest discover -s tests -v`.
