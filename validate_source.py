from __future__ import annotations

"""Validate legacy skate-tracking JSON before the migration is applied."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Type

from pydantic import BaseModel, ValidationError

from utility_scripts.helper import (
    OldCheckInOut,
    OldGrinding,
    OldInspection,
    OldSkate,
    OldUser,
)


EXPECTED_LOCATIONS = {"Storage", "Guest", "Maintenance", "Missing", "Disposal"}
EXPECTED_FINDINGS = {
    "OK",
    "Green Tear",
    "Amber Tear",
    "Superficial Wear & Tear",
    "Red Tear",
    "Damage to Blade",
    "Hook Missing",
    "Boot Missing",
    "Broken Laces",
    "Blunt Blade",
}
EXPECTED_FINDING_KEYS = {finding.casefold() for finding in EXPECTED_FINDINGS}


COLLECTIONS: dict[str, tuple[str, Type[BaseModel]]] = {
    "skates": ("skates.json", OldSkate),
    "inspections": ("inspections.json", OldInspection),
    "grindings": ("grindings.json", OldGrinding),
    "users": ("users.json", OldUser),
    "movements": ("movements.json", OldCheckInOut),
}


class SourceLoadError(Exception):
    pass


def normalize_extended_json(value: Any) -> Any:
    if isinstance(value, list):
        return [normalize_extended_json(item) for item in value]
    if isinstance(value, dict):
        if set(value) == {"$oid"}:
            return value["$oid"]
        if set(value) == {"$date"}:
            return value["$date"]
        return {key: normalize_extended_json(item) for key, item in value.items()}
    return value


def load_records(path: Path) -> list[dict[str, Any]]:
    try:
        with path.open(encoding="utf-8") as source_file:
            payload = normalize_extended_json(json.load(source_file))
    except (OSError, json.JSONDecodeError) as error:
        raise SourceLoadError(str(error)) from error

    if not isinstance(payload, list):
        raise SourceLoadError("expected the top-level JSON value to be an array")
    if not all(isinstance(record, dict) for record in payload):
        raise SourceLoadError("expected every array item to be an object")
    return payload


def sanitize_validation_errors(error: ValidationError) -> list[dict[str, Any]]:
    sanitized: list[dict[str, Any]] = []
    for item in error.errors(include_url=False):
        sanitized.append(
            {
                key: value
                for key, value in item.items()
                if key not in {"input", "ctx"}
            }
        )
    return sanitized


def validate_collection(
    collection_name: str,
    records: list[dict[str, Any]],
    model: Type[BaseModel],
) -> tuple[list[BaseModel], list[dict[str, Any]]]:
    valid_records: list[BaseModel] = []
    errors: list[dict[str, Any]] = []

    for index, record in enumerate(records):
        try:
            valid_records.append(model.model_validate(record))
        except ValidationError as error:
            errors.append(
                {
                    "record": index,
                    "id": record.get("_id"),
                    "errors": sanitize_validation_errors(error),
                }
            )

    return valid_records, errors


def find_missing_and_duplicate_ids(records: list[dict[str, Any]]) -> tuple[list[int], list[str]]:
    missing: list[int] = []
    seen: set[str] = set()
    duplicates: list[str] = []

    for index, record in enumerate(records):
        record_id = record.get("_id")
        if not record_id:
            missing.append(index)
            continue
        if record_id in seen:
            duplicates.append(str(record_id))
        seen.add(record_id)

    return missing, duplicates


def classify_validation_errors(errors: list[dict[str, Any]]) -> dict[str, int]:
    categories = {"missingFields": 0, "invalidDates": 0, "other": 0}
    for record_error in errors:
        for error in record_error.get("errors", []):
            error_type = error.get("type", "")
            location = error.get("loc", [])
            if error_type == "missing":
                categories["missingFields"] += 1
            elif "date" in error_type or any(
                field in {"createdAt", "updatedAt", "lastLoginAt", "lastInspectedAt", "lastGrindedAt"}
                for field in location
            ):
                categories["invalidDates"] += 1
            else:
                categories["other"] += 1
    return categories


def find_unexpected_values(
    collection_name: str,
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    unexpected: list[dict[str, Any]] = []
    for index, record in enumerate(records):
        values: list[tuple[str, Any, set[str]]] = []
        if collection_name in {"skates", "movements"}:
            values.append(("location", record.get("location"), EXPECTED_LOCATIONS))
        if collection_name == "inspections":
            for field in ("leftBootStatus", "rightBootStatus"):
                values.extend((field, value, EXPECTED_FINDINGS) for value in record.get(field, []))

        for field, value, expected in values:
            is_finding = field in {"leftBootStatus", "rightBootStatus"}
            comparable_value = value.casefold() if is_finding and isinstance(value, str) else value
            comparable_expected = EXPECTED_FINDING_KEYS if is_finding else expected
            if value is not None and comparable_value not in comparable_expected:
                unexpected.append(
                    {
                        "record": index,
                        "id": record.get("_id"),
                        "field": field,
                        "value": value,
                    }
                )
    return unexpected


def check_references(
    collections: dict[str, list[BaseModel]],
) -> list[dict[str, str]]:
    skate_ids = {record.id for record in collections["skates"]}
    user_ids = {record.id for record in collections["users"]}
    references: list[dict[str, str]] = []

    for collection_name in ("inspections", "grindings", "movements"):
        for record in collections[collection_name]:
            if record.skateId not in skate_ids:
                references.append(
                    {
                        "collection": collection_name,
                        "recordId": record.id,
                        "field": "skateId",
                        "value": record.skateId,
                    }
                )
            if record.userId not in user_ids:
                references.append(
                    {
                        "collection": collection_name,
                        "recordId": record.id,
                        "field": "userId",
                        "value": record.userId,
                    }
                )

    return references


def build_report(data_directory: Path) -> tuple[dict[str, Any], int]:
    report: dict[str, Any] = {
        "dataDirectory": str(data_directory),
        "collections": {},
        "brokenReferences": [],
        "diagnostics": {
            "missingIds": [],
            "duplicateIds": [],
            "invalidDates": [],
            "unexpectedValues": [],
        },
        "valid": True,
    }
    validated: dict[str, list[BaseModel]] = {}
    has_errors = False

    for collection_name, (filename, model) in COLLECTIONS.items():
        path = data_directory / filename
        collection_report: dict[str, Any] = {
            "file": filename,
            "model": model.__name__,
            "records": 0,
            "valid": 0,
            "invalid": 0,
            "errors": [],
        }

        try:
            records = load_records(path)
            missing_ids, duplicate_ids = find_missing_and_duplicate_ids(records)
            unexpected_values = find_unexpected_values(collection_name, records)
            report["diagnostics"]["missingIds"].extend(
                {"collection": collection_name, "record": index}
                for index in missing_ids
            )
            report["diagnostics"]["duplicateIds"].extend(
                {"collection": collection_name, "id": record_id}
                for record_id in duplicate_ids
            )
            report["diagnostics"]["unexpectedValues"].extend(
                {"collection": collection_name, **item}
                for item in unexpected_values
            )
            valid_records, errors = validate_collection(collection_name, records, model)
            collection_report["records"] = len(records)
            collection_report["valid"] = len(valid_records)
            collection_report["invalid"] = len(errors)
            collection_report["errors"] = errors
            collection_report["errorCategories"] = classify_validation_errors(errors)
            for item in errors:
                date_errors = [
                    error
                    for error in item.get("errors", [])
                    if "date" in error.get("type", "")
                    or any(
                        field in {"createdAt", "updatedAt", "lastLoginAt", "lastInspectedAt", "lastGrindedAt"}
                        for field in error.get("loc", [])
                    )
                ]
                if date_errors:
                    report["diagnostics"]["invalidDates"].append(
                        {
                            "collection": collection_name,
                            "record": item["record"],
                            "id": item.get("id"),
                            "errors": date_errors,
                        }
                    )
            validated[collection_name] = valid_records
            has_errors = has_errors or bool(
                errors or missing_ids or duplicate_ids or unexpected_values
            )
        except SourceLoadError as error:
            collection_report["invalid"] = 1
            collection_report["errors"] = [{"record": None, "error": str(error)}]
            validated[collection_name] = []
            has_errors = True

        report["collections"][collection_name] = collection_report

    broken_references = check_references(validated)
    report["brokenReferences"] = broken_references
    has_errors = has_errors or bool(broken_references)

    report["valid"] = not has_errors
    return report, 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate legacy skate-tracking JSON exports.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).parent / "data",
        help="directory containing the legacy JSON exports",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("validation-report.json"),
        help="path for the generated validation report",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report, exit_code = build_report(args.data_dir.resolve())
    args.report.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")

    for name, collection in report["collections"].items():
        print(
            f"{name}: {collection['valid']} valid, "
            f"{collection['invalid']} invalid"
        )
    for name, values in report["diagnostics"].items():
        print(f"{name}: {len(values)}")
    print(f"Broken references: {len(report['brokenReferences'])}")
    print(f"Report: {args.report.resolve()}")

    if report["valid"]:
        print("Validation passed.")
    else:
        print("Validation completed with warnings.", file=sys.stderr)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
