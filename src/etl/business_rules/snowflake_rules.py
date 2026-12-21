"""Configuration and SQL for Snowflake table-comparison business rules."""

from dataclasses import dataclass
import json


def quote_identifier(value: str) -> str:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ValueError("Snowflake identifiers must be nonempty strings without NUL characters.")
    return '"' + value.replace('"', '""') + '"'


@dataclass(frozen=True)
class ColumnPair:
    source: str
    target: str


@dataclass(frozen=True)
class ComparisonConfig:
    database: str
    schema: str
    source_table: str
    target_table: str
    source_key: str
    target_key: str
    columns: tuple[ColumnPair, ...]

    def __post_init__(self):
        for value in (self.database, self.schema, self.source_table, self.target_table,
                      self.source_key, self.target_key):
            quote_identifier(value)
        if not self.columns:
            raise ValueError("Select at least one pair of columns to compare.")
        for pair in self.columns:
            quote_identifier(pair.source)
            quote_identifier(pair.target)
        if len({pair.source for pair in self.columns}) != len(self.columns):
            raise ValueError("Each source column can only be selected once.")

    def to_json(self) -> str:
        return json.dumps({
            "version": 1,
            "database": self.database,
            "schema": self.schema,
            "source_table": self.source_table,
            "target_table": self.target_table,
            "source_key": self.source_key,
            "target_key": self.target_key,
            "columns": [{"source": pair.source, "target": pair.target} for pair in self.columns],
        }, indent=2)

    @classmethod
    def from_json(cls, text: str | bytes) -> "ComparisonConfig":
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError("Configuration must be valid UTF-8 JSON.") from exc
        if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
            raise ValueError("Unsupported or missing configuration version.")
        fields = ("database", "schema", "source_table", "target_table", "source_key", "target_key")
        if any(not isinstance(data.get(field), str) for field in fields):
            raise ValueError("Configuration is missing table or key names.")
        pairs = data.get("columns")
        if not isinstance(pairs, list) or any(
            not isinstance(pair, dict) or not isinstance(pair.get("source"), str)
            or not isinstance(pair.get("target"), str) for pair in pairs
        ):
            raise ValueError("Configuration columns must contain source and target names.")
        return cls(*(data[field] for field in fields),
                   columns=tuple(ColumnPair(pair["source"], pair["target"]) for pair in pairs))


def qualified_table(config: ComparisonConfig, table: str) -> str:
    return ".".join(quote_identifier(part) for part in (config.database, config.schema, table))


def key_statistics_query(config: ComparisonConfig, table: str, key: str) -> str:
    column = quote_identifier(key)
    return (
        f"SELECT COUNT(*), COUNT(*) - COUNT({column}), "
        f"COUNT({column}) - COUNT(DISTINCT {column}) "
        f"FROM {qualified_table(config, table)}"
    )


def comparison_query(config: ComparisonConfig) -> str:
    source_key = f"s.{quote_identifier(config.source_key)}"
    target_key = f"t.{quote_identifier(config.target_key)}"
    counts = [
        f"COALESCE(COUNT_IF({source_key} IS NULL), 0)",
        f"COALESCE(COUNT_IF({target_key} IS NULL), 0)",
    ]
    for pair in config.columns:
        source = f"s.{quote_identifier(pair.source)}"
        target = f"t.{quote_identifier(pair.target)}"
        counts.append(
            f"COALESCE(COUNT_IF({source_key} IS NOT NULL AND {target_key} IS NOT NULL "
            f"AND {source} IS DISTINCT FROM {target}), 0)"
        )
    return (
        f"SELECT {', '.join(counts)} "
        f"FROM {qualified_table(config, config.source_table)} s "
        f"FULL OUTER JOIN {qualified_table(config, config.target_table)} t "
        f"ON {source_key} = {target_key}"
    )
