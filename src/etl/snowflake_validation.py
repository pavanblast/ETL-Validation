from dataclasses import dataclass
from typing import Any

from cryptography.hazmat.primitives import serialization
import snowflake.connector
from snowflake.connector import SnowflakeConnection

from etl.business_rules.snowflake_rules import (
    ComparisonConfig,
    comparison_query,
    key_statistics_query,
    quote_identifier,
)


def connect_snowflake(settings: dict[str, Any]) -> SnowflakeConnection:
    required = ("account", "user", "private_key", "warehouse")
    missing = [key for key in required if not isinstance(settings.get(key), str) or not settings[key]]
    if missing:
        raise ValueError("Missing Snowflake secrets: " + ", ".join(missing))
    password = settings.get("private_key_passphrase")
    if password is not None and not isinstance(password, str):
        raise ValueError("Snowflake private_key_passphrase must be a string.")
    try:
        key = serialization.load_pem_private_key(
            settings["private_key"].encode("utf-8"),
            password=password.encode("utf-8") if password else None,
        )
        key_bytes = key.private_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid Snowflake private key or passphrase.") from exc
    options = {
        "account": settings["account"],
        "user": settings["user"],
        "warehouse": settings["warehouse"],
        "private_key": key_bytes,
    }
    if settings.get("role"):
        options["role"] = settings["role"]
    return snowflake.connector.connect(**options)


def _show_names(connection: SnowflakeConnection, query: str) -> list[str]:
    with connection.cursor() as cursor:
        cursor.execute(query)
        names = [column[0].lower() for column in cursor.description]
        index = names.index("name")
        return sorted(row[index] for row in cursor.fetchall())


def list_databases(connection: SnowflakeConnection) -> list[str]:
    return _show_names(connection, "SHOW DATABASES")


def list_schemas(connection: SnowflakeConnection, database: str) -> list[str]:
    return _show_names(connection, f"SHOW SCHEMAS IN DATABASE {quote_identifier(database)}")


def list_tables(connection: SnowflakeConnection, database: str, schema: str) -> list[str]:
    namespace = f"{quote_identifier(database)}.{quote_identifier(schema)}"
    tables = _show_names(connection, f"SHOW TERSE TABLES IN SCHEMA {namespace}")
    views = _show_names(connection, f"SHOW TERSE VIEWS IN SCHEMA {namespace}")
    return sorted(set(tables + views))


def list_columns(connection: SnowflakeConnection, database: str, schema: str, table: str) -> list[str]:
    name = ".".join(quote_identifier(part) for part in (database, schema, table))
    return _show_names(connection, f"DESCRIBE TABLE {name}")


@dataclass(frozen=True)
class ComparisonReport:
    source_rows: int
    target_rows: int
    source_null_keys: int
    target_null_keys: int
    source_duplicate_keys: int
    target_duplicate_keys: int
    missing_source: int | None
    missing_target: int | None
    mismatches: tuple[int, ...] | None

    @property
    def keys_valid(self) -> bool:
        return not any((self.source_null_keys, self.target_null_keys,
                        self.source_duplicate_keys, self.target_duplicate_keys))

    @property
    def success(self) -> bool:
        return (
            self.source_rows == self.target_rows
            and self.keys_valid
            and self.missing_source == 0
            and self.missing_target == 0
            and self.mismatches is not None
            and not any(self.mismatches)
        )


def run_comparison(connection: SnowflakeConnection, config: ComparisonConfig) -> ComparisonReport:
    with connection.cursor() as cursor:
        cursor.execute(key_statistics_query(config, config.source_table, config.source_key))
        source_rows, source_null, source_duplicates = cursor.fetchone()
        cursor.execute(key_statistics_query(config, config.target_table, config.target_key))
        target_rows, target_null, target_duplicates = cursor.fetchone()
        if any((source_null, target_null, source_duplicates, target_duplicates)):
            return ComparisonReport(source_rows, target_rows, source_null, target_null,
                                    source_duplicates, target_duplicates, None, None, None)
        cursor.execute(comparison_query(config))
        missing_source, missing_target, *mismatches = cursor.fetchone()
    return ComparisonReport(source_rows, target_rows, source_null, target_null,
                            source_duplicates, target_duplicates, missing_source,
                            missing_target, tuple(mismatches))
