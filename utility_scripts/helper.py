"""Shared models and helper logic for the skate-tracking migration pipeline."""

from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field

# ENUMS & CONSTANTS

WARNING_SKATE_STATUSES = {
    "Green Tear",
    "Amber Tear",
    "Superficial Wear & Tear",
}

VITAL_SKATE_STATUSES = {
    "Red Tear",
    "Damage to Blade",
    "Hook Missing",
    "Boot Missing",
    "Broken Laces",
    "Blunt Blade",
}


class LocationEnum(str, Enum):
    STORAGE = "Storage"
    GUEST = "Guest"
    MAINTENANCE = "Maintenance"
    MISSING = "Missing"
    DISPOSAL = "Disposal"


class SkateStatusEnum(str, Enum):
    OK = "OK"
    WARNING = "Warning"
    CAUTION = "Caution"
    OUT_OF_USE = "Out of Use"


class ActivityLogTypeEnum(str, Enum):
    SKATE_MOVED = "Skate Moved"
    SKATE_CREATED = "Skate Created"
    SKATE_EDITED = "Skate Edited"
    SKATE_STATUS_UPDATED = "Skate Status Updated"
    INSPECTION_REPORT_CREATED = "Inspection Report Created"
    GRINDING_REPORT_CREATED = "Grinding Report Created"
    OUT_OF_USE_REASON_UPDATED = "Out of Use Reason Updated"


def calculate_inspection_status(left_boot: List[str], right_boot: List[str]) -> str:
    """Calculates status based on inspection boot findings."""
    all_findings = set(left_boot + right_boot)
    
    if any(status in WARNING_SKATE_STATUSES for status in all_findings):
        return SkateStatusEnum.WARNING.value
    if any(status in VITAL_SKATE_STATUSES for status in all_findings):
        return SkateStatusEnum.CAUTION.value
        
    return SkateStatusEnum.OK.value


# OLD SCHEMA MODELS

class OldSkate(BaseModel):
    id: str = Field(alias="_id")
    skateId: str
    pairNumber: str
    size: str
    type: str
    usesSinceLastInspection: int = 0
    usesSinceLastGrinding: int = 0
    lastInspectedAt: Optional[datetime] = None
    lastGrindedAt: Optional[datetime] = None
    location: str
    inUse: bool
    deletedAt: Optional[datetime] = None
    createdAt: datetime
    updatedAt: datetime

    class Config:
        populate_by_name = True


class OldInspection(BaseModel):
    id: str = Field(alias="_id")
    skateId: str
    userId: str
    leftBootStatus: List[str] = Field(default_factory=list)
    rightBootStatus: List[str] = Field(default_factory=list)
    maintenanceNotes: Optional[str] = ""
    createdAt: datetime
    updatedAt: datetime

    class Config:
        populate_by_name = True


class OldGrinding(BaseModel):
    id: str = Field(alias="_id")
    skateId: str
    userId: str
    leftBootCount: int
    rightBootCount: int
    driedAndCleaned: bool
    createdAt: datetime

    class Config:
        populate_by_name = True


class OldUser(BaseModel):
    id: str = Field(alias="_id")
    username: str
    email: str
    password: str
    type: str
    lastLoginAt: Optional[datetime] = None
    deletedAt: Optional[datetime] = None
    pin: Optional[str] = None
    createdAt: datetime
    updatedAt: datetime

    class Config:
        populate_by_name = True


class OldCheckInOut(BaseModel):
    id: str = Field(alias="_id")
    skateId: str
    userId: str
    location: str
    createdAt: datetime

    class Config:
        populate_by_name = True


# NEW SCHEMA MODELS

class NewSkate(BaseModel):
    id: str = Field(alias="_id")
    skateId: str
    pairNumber: str
    size: str
    type: str
    location: LocationEnum = LocationEnum.STORAGE
    status: SkateStatusEnum = SkateStatusEnum.OK
    usesSinceLastInspection: int = 0
    usesSinceLastGrinding: int = 0
    lastInspectionId: Optional[str] = None
    lastGrindingReportId: Optional[str] = None
    lastMovementId: Optional[str] = None
    outOfUseReason: Optional[str] = None
    createdAt: datetime
    updatedAt: datetime

    class Config:
        populate_by_name = True


class NewInspection(BaseModel):
    id: str = Field(alias="_id")
    skateId: str
    userId: str
    leftBootResult: List[str] = Field(default_factory=list)
    rightBootResult: List[str] = Field(default_factory=list)
    automaticActions: List[str] = Field(default_factory=list)
    resultingStatus: str
    notes: Optional[str] = ""
    createdAt: datetime
    updatedAt: datetime

    class Config:
        populate_by_name = True


class NewGrinding(BaseModel):
    id: str = Field(alias="_id")
    skateId: str
    userId: str
    driedAndCleaned: bool
    resultingStatus: Optional[str] = None
    createdAt: datetime

    class Config:
        populate_by_name = True


class NewUser(BaseModel):
    id: str = Field(alias="_id")
    username: str
    email: str
    createdAt: datetime
    updatedAt: datetime

    class Config:
        populate_by_name = True


class NewSkateMovement(BaseModel):
    id: str = Field(alias="_id")
    skateId: str
    userId: str
    from_location: Optional[str] = Field(default=None, alias="from")
    to: str
    movementReason: str = ""
    source: str = "Scan"
    createdAt: datetime
    updatedAt: datetime

    class Config:
        populate_by_name = True


class ActivityLog(BaseModel):
    id: Optional[str] = Field(default=None, alias="_id")
    skateId: str
    userId: str
    type: ActivityLogTypeEnum
    message: str
    newValue: Optional[str] = None
    previousValue: Optional[str] = None
    referenceId: str
    createdAt: datetime
    updatedAt: Optional[datetime] = None

    class Config:
        populate_by_name = True