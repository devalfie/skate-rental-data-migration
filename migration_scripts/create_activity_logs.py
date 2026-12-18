from __future__ import annotations

"""Build activity-log records from the transformed migration collections."""

import argparse
import json
from pathlib import Path
from typing import Any, Iterable

from utility_scripts.helper import (
    ActivityLog,
    ActivityLogTypeEnum,
    NewGrinding,
    NewInspection,
    NewSkateMovement,
)


def load_collection(input_directory: Path, collection_name: str) -> list[dict[str, Any]]:
    path = input_directory / f"{collection_name}.json"
    with path.open(encoding="utf-8") as source_file:
        records = json.load(source_file)
    if not isinstance(records, list):
        raise ValueError(f"{path} must contain a JSON array")
    return records


def dump_logs(logs: Iterable[ActivityLog]) -> list[dict[str, Any]]:
    return [
        log.model_dump(by_alias=True, mode="json", exclude_none=True)
        for log in logs
    ]


def inspection_logs(records: list[dict[str, Any]]) -> list[ActivityLog]:
    logs: list[ActivityLog] = []
    for record in records:
        inspection = NewInspection.model_validate(record)
        logs.append(
            ActivityLog(
                skateId=inspection.skateId,
                userId=inspection.userId,
                type=ActivityLogTypeEnum.INSPECTION_REPORT_CREATED,
                message="Inspection report created",
                newValue=inspection.resultingStatus,
                referenceId=inspection.id,
                createdAt=inspection.createdAt,
            )
        )
    return logs


def grinding_logs(records: list[dict[str, Any]]) -> list[ActivityLog]:
    logs: list[ActivityLog] = []
    for record in records:
        grinding = NewGrinding.model_validate(record)
        logs.append(
            ActivityLog(
                skateId=grinding.skateId,
                userId=grinding.userId,
                type=ActivityLogTypeEnum.GRINDING_REPORT_CREATED,
                message="Grinding report created",
                newValue=grinding.resultingStatus,
                referenceId=grinding.id,
                createdAt=grinding.createdAt,
            )
        )
    return logs


def movement_logs(records: list[dict[str, Any]]) -> list[ActivityLog]:
    logs: list[ActivityLog] = []
    for record in records:
        movement = NewSkateMovement.model_validate(record)
        logs.append(
            ActivityLog(
                skateId=movement.skateId,
                userId=movement.userId,
                type=ActivityLogTypeEnum.SKATE_MOVED,
                message="Skate moved",
                newValue=movement.to,
                previousValue=movement.from_location,
                referenceId=movement.id,
                createdAt=movement.createdAt,
            )
        )
    return logs


def create_activity_logs(input_directory: Path) -> list[dict[str, Any]]:
    return create_activity_logs_from_collections(
        {
            collection_name: load_collection(input_directory, collection_name)
            for collection_name in ("inspections", "grindings", "movements")
        }
    )


def create_activity_logs_from_collections(
    collections: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    logs: list[ActivityLog] = []
    logs.extend(inspection_logs(collections["inspections"]))
    logs.extend(grinding_logs(collections["grindings"]))
    logs.extend(movement_logs(collections["movements"]))
    logs.sort(key=lambda log: log.createdAt)
    return dump_logs(logs)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create migration activity logs from transformed collections."
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path(__file__).parent / "transformed",
        help="directory containing transformed collections",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).parent / "transformed" / "activity_logs.json",
        help="path for the generated activity-log collection",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logs = create_activity_logs(args.input_dir.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(logs, indent=2) + "\n", encoding="utf-8")
    print(f"Activity logs: {len(logs)} generated")
    print(f"Output: {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
