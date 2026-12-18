"""Generate fictional legacy exports for trying the migration end to end.

Every record is synthetic: names, emails, IDs and hashes are random. A few
defects are planted on purpose (missing fields, a duplicate skate ID and broken
references) so the validator and migration reports have something to find.

    python tools/generate_sample_data.py            # writes data/*.json
    python tools/generate_sample_data.py --seed 7   # different, repeatable set
"""

from __future__ import annotations

import argparse
import json
import random
import string
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCATIONS = ["Storage", "Guest", "Maintenance", "Missing", "Disposal"]
LOCATION_WEIGHTS = [70, 18, 7, 3, 2]
FINDINGS = [
    "OK", "Green Tear", "Amber Tear", "Superficial Wear & Tear", "Red Tear",
    "Damage to Blade", "Hook Missing", "Boot Missing", "Broken Laces", "Blunt Blade",
]
FINDING_WEIGHTS = [60, 8, 6, 8, 3, 3, 3, 1, 5, 3]
SIZES = [f"J{n}" for n in range(8, 14)] + [str(n) for n in range(1, 13)]
TYPES = ["Rental", "Hockey", "Figure"]
FIRST = ["Sam", "Alex", "Jordan", "Casey", "Riley", "Morgan", "Taylor", "Jamie"]
LAST = ["Example", "Sample", "Testerton", "Placeholder", "Demo", "Fictional"]


def oid(rng: random.Random) -> dict[str, str]:
    return {"$oid": "".join(rng.choices("0123456789abcdef", k=24))}


def date(value: datetime) -> dict[str, str]:
    return {"$date": value.isoformat(timespec="milliseconds").replace("+00:00", "Z")}


def fake_hash(rng: random.Random) -> str:
    """Random string shaped like a bcrypt hash. It is not a hash of anything."""
    alphabet = string.ascii_letters + string.digits + "./"
    return "$2b$05$" + "".join(rng.choices(alphabet, k=53))


def build(seed: int) -> dict[str, list[dict]]:
    rng = random.Random(seed)
    now = datetime(2026, 9, 23, 17, 0, tzinfo=timezone.utc)
    ago = lambda days: now - timedelta(days=days, seconds=rng.randint(0, 86_400))

    users = []
    for index, kind in enumerate(["Administrator"] + ["Staff"] * 7):
        first, last = FIRST[index], rng.choice(LAST)
        created = ago(rng.randint(200, 800))
        users.append({
            "_id": oid(rng),
            "username": f"{first} {last}",
            "email": f"{first.lower()}.{last.lower()}@example.com",
            "password": fake_hash(rng),
            "type": kind,
            "lastLoginAt": date(ago(rng.randint(0, 30))),
            "deletedAt": None,
            "pin": fake_hash(rng),
            "createdAt": date(created),
            "updatedAt": date(ago(rng.randint(0, 60))),
        })

    skates = []
    for pair in range(1, 61):
        size = rng.choice(SIZES)
        created = ago(rng.randint(100, 900))
        skates.append({
            "_id": oid(rng),
            "skateId": f"{size}.{pair}",
            "pairNumber": str(pair),
            "size": size,
            "type": rng.choice(TYPES),
            "usesSinceLastInspection": rng.randint(0, 6),
            "usesSinceLastGrinding": rng.randint(0, 25),
            "lastInspectedAt": date(ago(rng.randint(0, 20))),
            "lastGrindedAt": date(ago(rng.randint(10, 90))),
            "location": rng.choices(LOCATIONS, LOCATION_WEIGHTS)[0],
            "deletedAt": None,
            "inUse": True,
            "disposalDate": None,
            "createdAt": date(created),
            "updatedAt": date(ago(rng.randint(0, 20))),
        })
    # Planted defect: a re-registered pair that reuses an existing skateId.
    duplicate = dict(skates[4], _id=oid(rng), updatedAt=date(ago(1)))
    skates.append(duplicate)

    skate_ids = [s["_id"] for s in skates]
    user_ids = [u["_id"] for u in users]

    def boot() -> list[str]:
        return [rng.choices(FINDINGS, FINDING_WEIGHTS)[0]]

    inspections = []
    for _ in range(80):
        when = ago(rng.randint(0, 30))
        inspections.append({
            "_id": oid(rng), "skateId": rng.choice(skate_ids), "userId": rng.choice(user_ids),
            "leftBootStatus": boot(), "rightBootStatus": boot(),
            "maintenanceNotes": rng.choice(["", "", "", "Laces replaced", "Re-sharpen next cycle"]),
            "createdAt": date(when), "updatedAt": date(when),
        })
    # Planted defect: an inspection for a skate that no longer exists.
    inspections[7]["skateId"] = oid(rng)

    grindings = []
    for _ in range(40):
        grindings.append({
            "_id": oid(rng), "skateId": rng.choice(skate_ids), "userId": rng.choice(user_ids),
            "leftBootCount": rng.randint(1, 3), "rightBootCount": rng.randint(1, 3),
            "driedAndCleaned": rng.random() > 0.1, "createdAt": date(ago(rng.randint(0, 60))),
        })
    # Planted defect: older exports are missing the per-boot counts.
    for record in grindings[:3]:
        del record["leftBootCount"], record["rightBootCount"]

    movements = []
    for _ in range(120):
        movements.append({
            "_id": oid(rng), "skateId": rng.choice(skate_ids), "userId": rng.choice(user_ids),
            "location": rng.choices(LOCATIONS[:3], [45, 45, 10])[0], "isSwap": rng.random() < 0.05,
            "createdAt": date(ago(rng.randint(0, 14))),
        })

    return {"users": users, "skates": skates, "inspections": inspections,
            "grindings": grindings, "movements": movements}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--out", type=Path, default=ROOT / "data")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    for name, records in build(args.seed).items():
        path = args.out / f"{name}.json"
        path.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {len(records):>4} records to {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
