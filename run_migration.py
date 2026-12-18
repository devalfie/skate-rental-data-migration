from __future__ import annotations

"""Write transformed collections into the target migration output."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from migration_scripts.create_activity_logs import create_activity_logs_from_collections
from migration_scripts.transform_records import transform_all


WRITE_ORDER = (
    "users",
    "skates",
    "inspections",
    "grindings",
    "movements",
    "activity_logs",
)


class MigrationError(Exception):
    pass


def record_key(collection_name: str, record: dict[str, Any]) -> tuple[str, str]:
    if collection_name == "activity_logs":
        return (str(record.get("referenceId")), str(record.get("type")))
    return (str(record.get("_id")), "")


def merge_records(
    collection_name: str,
    incoming: list[dict[str, Any]],
    destination: Path,
    replace: bool,
) -> tuple[list[dict[str, Any]], int, list[dict[str, Any]]]:
    path = destination / f"{collection_name}.json"
    existing: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    # Load the current destination file only when this is a non-replacement merge.
    if not replace and path.exists():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, list):
                raise ValueError("existing file must contain a JSON array")
            existing = payload
        except (OSError, json.JSONDecodeError, ValueError) as error:
            errors.append({"collection": collection_name, "error": str(error)})
            return [], 0, errors

    # Use a stable key so each record is effectively de-duped before the write step.
    merged: dict[tuple[str, str], dict[str, Any]] = {
        record_key(collection_name, record): record for record in existing
    }
    skipped = 0
    for record in incoming:
        key = record_key(collection_name, record)
        # Keep the existing record when duplicates are found and replacement is disabled.
        if key in merged and not replace:
            skipped += 1
            continue
        merged[key] = record

    return list(merged.values()), skipped, errors


def write_collection(destination: Path, collection_name: str, records: list[dict[str, Any]]) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / f"{collection_name}.json"
    temporary_path = path.with_suffix(".json.tmp")
    temporary_path.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    temporary_path.replace(path)


def build_migration(data_directory: Path) -> dict[str, list[dict[str, Any]]]:
    transformed = transform_all(data_directory)
    transformed["activity_logs"] = create_activity_logs_from_collections(transformed)
    return transformed


def run_migration(
    data_directory: Path,
    destination: Path,
    dry_run: bool,
    replace: bool,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "startedAt": datetime.now(timezone.utc).isoformat(),
        "dryRun": dry_run,
        "replace": replace,
        "collections": {},
        "errors": [],
        "completed": False,
    }

    try:
        incoming = build_migration(data_directory)
    except Exception as error:
        report["errors"].append({"stage": "transform", "error": str(error)})
        return report

    for collection_name in WRITE_ORDER:
        records, skipped, errors = merge_records(
            collection_name,
            incoming[collection_name],
            destination,
            replace,
        )
        report["collections"][collection_name] = {
            "incoming": len(incoming[collection_name]),
            "written": len(records),
            "skippedDuplicates": skipped,
        }
        report["errors"].extend(errors)
        if not dry_run and not errors:
            try:
                write_collection(destination, collection_name, records)
            except OSError as error:
                report["errors"].append(
                    {"collection": collection_name, "stage": "write", "error": str(error)}
                )

    report["completed"] = not report["errors"]
    report["finishedAt"] = datetime.now(timezone.utc).isoformat()
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the skate-tracking migration load stage.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).parent / "data",
        help="directory containing legacy JSON exports",
    )
    parser.add_argument(
        "--destination",
        type=Path,
        default=Path(__file__).parent / "migration-output",
        help="file-backed target directory used for this migration run",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="write collections; without this flag the command is a dry run",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="replace existing target records instead of skipping duplicate keys",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path(__file__).parent / "migration-report.json",
        help="path for the migration summary",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = run_migration(
        args.data_dir.resolve(),
        args.destination.resolve(),
        dry_run=not args.write,
        replace=args.replace,
    )
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    mode = "dry run" if report["dryRun"] else "write"
    print(f"Migration {mode} completed: {report['completed']}")
    for collection_name, collection in report["collections"].items():
        print(
            f"{collection_name}: {collection['incoming']} incoming, "
            f"{collection['written']} planned, "
            f"{collection['skippedDuplicates']} duplicates skipped"
        )
    print(f"Errors: {len(report['errors'])}")
    print(f"Report: {args.report.resolve()}")
    return 0 if report["completed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
