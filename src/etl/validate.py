import argparse
from pathlib import Path
import sqlite3

from etl.validation import validate_connection


DEFAULT_DB_PATH = (
    r"C:\Users\pchingepa\AppData\Roaming\DBeaverData\workspace6"
    r"\.metadata\sample-database-sqlite-1\Chinook.db"
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate FMCG product transformations.")
    parser.add_argument("database", nargs="?", default=DEFAULT_DB_PATH, help="SQLite database path")
    args = parser.parse_args()
    database_uri = Path(args.database).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(database_uri, uri=True) as connection:
        try:
            report = validate_connection(connection)
        finally:
            connection.close()

    print(f"Source Rows : {report.source_count}")
    print(f"Target Rows : {report.target_count}")
    print(f"Joined Rows : {report.joined_count}")
    print(f"\nOverall Success: {report.success}\n")
    for rule in report.rules:
        print(f"{'PASS' if rule.success else 'FAIL'}: {rule.description}")
        if rule.failed_rows is not None and not rule.failed_rows.empty:
            print(rule.failed_rows.to_string(index=False))
    print("\nValidation Complete")


if __name__ == "__main__":
    main()
