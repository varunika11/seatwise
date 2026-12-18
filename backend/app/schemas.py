"""Request and response shapes for the API (Pydantic v2)."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.allocation.strategies import STRATEGIES

# No null character: Postgres rejects it in a query, which would be a 500.
NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200,
                                            pattern=r"^[^\x00]*$")]


# --- requests ------------------------------------------------------------------

class LoginIn(BaseModel):
    username: NonEmpty
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class RunIn(BaseModel):
    strategies: list[str] = Field(default_factory=lambda: list(STRATEGIES), min_length=1)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)

    @field_validator("strategies")
    @classmethod
    def known_and_unique(cls, value):
        unknown = [s for s in value if s not in STRATEGIES]
        if unknown:
            raise ValueError(f"unknown strategy {unknown}; choose from {list(STRATEGIES)}")
        if len(set(value)) != len(value):
            raise ValueError("each strategy may appear only once")
        return value


class LookupIn(BaseModel):
    student_id: NonEmpty
    name: NonEmpty


# --- responses -----------------------------------------------------------------

class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class RowErrorOut(BaseModel):
    row: int | None
    column: str | None
    message: str


class ImportReportOut(BaseModel):
    ok: bool
    total_rows: int
    imported: int
    errors: list[RowErrorOut]
    geocoded: int
    cache_hits: int


class CenterOut(BaseModel):
    center_code: str
    name: str
    city: str
    address: str
    capacity: int
    lat: float
    lng: float


class StudentOut(BaseModel):
    student_id: str
    name: str
    city: str
    address: str
    lat: float
    lng: float


class CitySummary(BaseModel):
    city: str
    students: int
    centers: int
    seats: int
    feasible: bool


class DatasetSummaryOut(BaseModel):
    cities: list[CitySummary]
    total_students: int
    total_centers: int
    total_seats: int
    runs: int
    published_run_id: int | None


class RunOut(BaseModel):
    id: int
    strategy: str
    status: str
    seed: int | None
    is_published: bool
    created_at: datetime
    runtime_ms: float | None
    assigned: int | None = None
    unassigned: int | None = None
    total_km: float | None = None
    avg_km: float | None = None
    max_km: float | None = None
    all_feasible: bool | None = None
    error: str | None = None


class CenterLoadOut(BaseModel):
    center_code: str
    center_name: str
    city: str
    assigned: int
    capacity: int


class UnassignedOut(BaseModel):
    student_id: str
    name: str
    city: str
    reason: str | None


class RunDetailOut(RunOut):
    cities: list[CitySummary] = []
    per_center_load: list[CenterLoadOut] = []
    unassigned_students: list[UnassignedOut] = []


class AllocationPairOut(BaseModel):
    student_id: str
    student_lat: float
    student_lng: float
    center_code: str
    center_lat: float
    center_lng: float
    distance_km: float


class LookupCenterOut(BaseModel):
    code: str
    name: str
    address: str
    lat: float
    lng: float


class LookupOut(BaseModel):
    """What a student sees. Deliberately contains no student coordinates."""

    student_id: str
    name: str
    city: str
    status: str  # "assigned" or "unassigned"
    center: LookupCenterOut | None
    distance_km: float | None
    reason: str | None
