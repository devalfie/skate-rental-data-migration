from __future__ import annotations

"""Transform legacy skate-tracking records into the new schema format."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Iterable

from pydantic import BaseModel

from utility_scripts.helper import (
    NewGrinding,
    NewInspection,
    NewSkate,
    NewSkateMovement,
    NewUser,
    OldCheckInOut,
    OldInspection,
    OldSkate,
    OldUser,
    calculate_inspection_status,
)
from validate_source import COLLECTIONS, load_records


FINDING_NAMES = {
    "ok": "OK",
    "green tear": "Green Tear",
    "amber tear": "Amber Tear",
    "superficial wear & tear": "Superficial Wear & Tear",
    "red tear": "Red Tear",
    "damage to blade": "Damage to Blade",
    "hook missing": "Hook Missing",
    "boot missing": "Boot Missing",
    "broken laces": "Broken Laces",
    "blunt blade": "Blunt Blade",
}


def canonical_finding(value: str) -> str:
    return FINDING_NAMES.get(value.casefold(), value)


def transform_findings(values: Iterable[str]) -> list[str]:
    return [canonical_finding(value) for value in values]


def dump_models(records: Iterable[BaseModel]) -> list[dict[str, Any]]:
    return [record.model_dump(by_alias=True, mode="json") for record in records]


def latest_by_skate(records: Iterable[BaseModel]) -> dict[str, BaseModel]:
    latest: dict[str, BaseModel] = {}
    for record in records:
        current = latest.get(record.skateId)
        if current is None or record.createdAt > current.createdAt:
            latest[record.skateId] = record
    return latest


def transform_skates(
    records: list[dict[str, Any]],
    latest_inspections: dict[str, NewInspection],
    latest_grindings: dict[str, NewGrinding],
    latest_movements: dict[str, NewSkateMovement],
) -> list[NewSkate]:
    transformed: list[NewSkate] = []
    for record in records:
        old = OldSkate.model_validate(record)
        latest_inspection = latest_inspections.get(old.id)
        status = latest_inspection.resultingStatus if latest_inspection else "OK"
        if not old.inUse:
            status = "Out of Use"

        transformed.append(
            NewSkate(
                _id=old.id,
                skateId=old.skateId,
                pairNumber=old.pairNumber,
                size=old.size,
                type=old.type,
                location=old.location,
                status=status,
                usesSinceLastInspection=old.usesSinceLastInspection,
                usesSinceLastGrinding=old.usesSinceLastGrinding,
                lastInspectionId=latest_inspection.id if latest_inspection else None,
                lastGrindingReportId=(
                    latest_grindings[old.id].id if old.id in latest_grindings else None
                ),
                lastMovementId=(
                    latest_movements[old.id].id if old.id in latest_movements else None
                ),
                outOfUseReason=None,
                createdAt=old.createdAt,
                updatedAt=old.updatedAt,
            )
        )
    return transformed


def transform_inspections(records: list[dict[str, Any]]) -> list[NewInspection]:
    transformed: list[NewInspection] = []
    for record in records:
        old = OldInspection.model_validate(record)
        left_results = transform_findings(old.leftBootStatus)
        right_results = transform_findings(old.rightBootStatus)
        transformed.append(
            NewInspection(
                _id=old.id,
                skateId=old.skateId,
                userId=old.userId,
                leftBootResult=left_results,
                rightBootResult=right_results,
                automaticActions=[],
                resultingStatus=calculate_inspection_status(left_results, right_results),
                notes=old.maintenanceNotes or "",
                createdAt=old.createdAt,
                updatedAt=old.updatedAt,
            )
        )
    return transformed


def transform_grindings(records: list[dict[str, Any]]) -> list[NewGrinding]:
    transformed: list[NewGrinding] = []
    for record in records:
        # Boot counts existed only in the old schema and are not required by NewGrinding.
        transformed.append(
            NewGrinding(
                _id=record["_id"],
                skateId=record["skateId"],
                userId=record["userId"],
                driedAndCleaned=record["driedAndCleaned"],
                resultingStatus=None,
                createdAt=record["createdAt"],
            )
        )
    return transformed


def transform_users(records: list[dict[str, Any]]) -> list[NewUser]:
    transformed: list[NewUser] = []
    for record in records:
        old = OldUser.model_validate(record)
        transformed.append(
            NewUser(
                _id=old.id,
                username=old.username,
                email=old.email,
                createdAt=old.createdAt,
                updatedAt=old.updatedAt,
            )
        )
    return transformed


def transform_movements(records: list[dict[str, Any]]) -> list[NewSkateMovement]:
    transformed: list[NewSkateMovement] = []
    for record in records:
        old = OldCheckInOut.model_validate(record)
        transformed.append(
            NewSkateMovement(
                _id=old.id,
                skateId=old.skateId,
                userId=old.userId,
                from_location=None,
                to=old.location,
                movementReason="",
                source="Scan",
                createdAt=old.createdAt,
                updatedAt=old.createdAt,
            )
        )
    return transformed


def load_and_normalize(data_directory: Path) -> dict[str, list[dict[str, Any]]]:
    return {
        collection_name: load_records(data_directory / filename)
        for collection_name, (filename, _) in COLLECTIONS.items()
    }


def transform_all(data_directory: Path) -> dict[str, list[dict[str, Any]]]:
    raw = load_and_normalize(data_directory)
    inspections = transform_inspections(raw["inspections"])
    grindings = transform_grindings(raw["grindings"])
    movements = transform_movements(raw["movements"])

    inspection_by_skate = latest_by_skate(inspections)
    grinding_by_skate = latest_by_skate(grindings)
    movement_by_skate = latest_by_skate(movements)

    return {
        "skates": dump_models(
            transform_skates(
                raw["skates"],
                inspection_by_skate,
                grinding_by_skate,
                movement_by_skate,
            )
        ),
        "inspections": dump_models(inspections),
        "grindings": dump_models(grindings),
        "users": dump_models(transform_users(raw["users"])),
        "movements": dump_models(movements),
    }


def write_output(output_directory: Path, transformed: dict[str, list[dict[str, Any]]]) -> None:
    output_directory.mkdir(parents=True, exist_ok=True)
    for collection_name, records in transformed.items():
        output_path = output_directory / f"{collection_name}.json"
        output_path.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")


def duplicate_skate_ids(records: list[dict[str, Any]]) -> list[str]:
    counts: dict[str, int] = {}
    for record in records:
        skate_id = record["skateId"]
        counts[skate_id] = counts.get(skate_id, 0) + 1
    return sorted(skate_id for skate_id, count in counts.items() if count > 1)


def broken_output_references(transformed: dict[str, list[dict[str, Any]]]) -> int:
    skate_ids = {record["_id"] for record in transformed["skates"]}
    user_ids = {record["_id"] for record in transformed["users"]}
    broken = 0
    for collection_name in ("inspections", "grindings", "movements"):
        for record in transformed[collection_name]:
            broken += record["skateId"] not in skate_ids
            broken += record["userId"] not in user_ids
    return broken


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Transform legacy skate-tracking exports.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).parent / "data",
        help="directory containing legacy JSON exports",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).parent / "transformed",
        help="directory for new-schema JSON files",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    transformed = transform_all(args.data_dir.resolve())
    write_output(args.output_dir.resolve(), transformed)
    duplicate_ids = duplicate_skate_ids(transformed["skates"])
    broken_references = broken_output_references(transformed)
    for collection_name, records in transformed.items():
        print(f"{collection_name}: {len(records)} transformed")
    print(f"Duplicate skate IDs: {len(duplicate_ids)}")
    print(f"Broken references: {broken_references}")
    print(f"Output: {args.output_dir.resolve()}")
    if duplicate_ids or broken_references:
        print(
            "Transformation completed with warnings: output has target uniqueness or reference issues.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
