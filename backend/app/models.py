"""Database tables. Length limits are shared with the CSV importer."""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

ID_MAX = 50
NAME_MAX = 200
CITY_MAX = 100
ADDRESS_MAX = 500


class Center(Base):
    __tablename__ = "centers"

    id: Mapped[int] = mapped_column(primary_key=True)
    center_code: Mapped[str] = mapped_column(String(ID_MAX), unique=True)
    name: Mapped[str] = mapped_column(String(NAME_MAX))
    city: Mapped[str] = mapped_column(String(CITY_MAX))  # as written in the CSV
    city_key: Mapped[str] = mapped_column(String(CITY_MAX), index=True)  # normalised, for matching
    address: Mapped[str] = mapped_column(String(ADDRESS_MAX))
    capacity: Mapped[int] = mapped_column(Integer)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)


class Student(Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(ID_MAX), unique=True)  # student_id from the CSV
    name: Mapped[str] = mapped_column(String(NAME_MAX))
    city: Mapped[str] = mapped_column(String(CITY_MAX))
    city_key: Mapped[str] = mapped_column(String(CITY_MAX), index=True)
    address: Mapped[str] = mapped_column(String(ADDRESS_MAX))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)


class AllocationRun(Base):
    __tablename__ = "allocation_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    strategy: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    seed: Mapped[int | None] = mapped_column(Integer)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)
    metrics: Mapped[dict | None] = mapped_column(JSON)
    runtime_ms: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Allocation(Base):
    __tablename__ = "allocations"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("allocation_runs.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    center_id: Mapped[int | None] = mapped_column(ForeignKey("centers.id"))  # None = unassigned
    distance_km: Mapped[float | None] = mapped_column(Float)
    reason: Mapped[str | None] = mapped_column(String(30))  # why unassigned


class GeocodeCache(Base):
    __tablename__ = "geocode_cache"

    query_key: Mapped[str] = mapped_column(String(ADDRESS_MAX), primary_key=True)  # normalised address
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20))  # "ok" or "not_found"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
