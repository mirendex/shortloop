"""SQLite (or any SQLAlchemy URL) record of every video made, where it was published and how it did."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from shortloop.analytics.retention import RetentionCurve
from shortloop.analytics.sources import VideoMetrics
from shortloop.analytics.transcript import DropLine, explain_drop
from shortloop.models import Observation, WordTiming


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class VideoRow(Base):
    __tablename__ = "videos"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    format: Mapped[str] = mapped_column(String(60), default="")
    arms: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    words: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    output_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    platform_id: Mapped[str | None] = mapped_column(String(120), nullable=True, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MetricsRow(Base):
    __tablename__ = "metrics"

    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id"), primary_key=True)
    values: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    curve: Mapped[list[list[float]]] = mapped_column(JSON, default=list)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


@dataclass(frozen=True)
class VideoRecord:
    id: str
    title: str
    format: str
    arms: dict[str, str]
    duration: float
    words: list[WordTiming]
    output_path: str | None = None
    platform_id: str | None = None


class Repository:
    def __init__(self, url: str) -> None:
        self._engine = create_engine(url)
        Base.metadata.create_all(self._engine)

    @classmethod
    def at(cls, path: str | Path) -> Repository:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        return cls(f"sqlite:///{path}")

    def add_video(self, record: VideoRecord) -> None:
        with Session(self._engine) as session:
            row = session.get(VideoRow, record.id) or VideoRow(id=record.id)
            row.title = record.title
            row.format = record.format
            row.arms = dict(record.arms)
            row.duration = record.duration
            row.words = [w.model_dump() for w in record.words]
            row.output_path = record.output_path
            session.add(row)
            session.commit()

    def mark_published(self, video_id: str, platform_id: str, at: datetime | None = None) -> None:
        with Session(self._engine) as session:
            row = session.get(VideoRow, video_id)
            if row is None:
                raise KeyError(f"no video {video_id!r}")
            row.platform_id = platform_id
            row.published_at = at or _now()
            session.commit()

    def get(self, video_id: str) -> VideoRecord | None:
        with Session(self._engine) as session:
            row = session.get(VideoRow, video_id)
            return _record(row) if row else None

    def videos(self, *, published: bool | None = None) -> list[VideoRecord]:
        query = select(VideoRow).order_by(VideoRow.created_at.desc())
        if published is True:
            query = query.where(VideoRow.platform_id.is_not(None))
        elif published is False:
            query = query.where(VideoRow.platform_id.is_(None))
        with Session(self._engine) as session:
            return [_record(row) for row in session.scalars(query)]

    def recent_titles(self, limit: int = 40) -> list[str]:
        """Oldest first, so the newest titles end the list the prompt shows."""
        return [v.title for v in self.videos()[:limit]][::-1]

    def recent_formats(self, limit: int = 5) -> list[str]:
        """Newest first."""
        return [v.format for v in self.videos()[:limit] if v.format]

    def save_metrics(self, video_id: str, metrics: VideoMetrics) -> None:
        with Session(self._engine) as session:
            row = session.get(MetricsRow, video_id) or MetricsRow(video_id=video_id)
            row.values = metrics.all_metrics()
            row.curve = [[r, v] for r, v in metrics.curve.points] if metrics.curve else []
            row.fetched_at = _now()
            session.add(row)
            session.commit()

    def metrics(self, video_id: str) -> tuple[dict[str, float], list[tuple[float, float]]] | None:
        """Stored numbers and retention points for one video, or None before any import."""
        with Session(self._engine) as session:
            row = session.get(MetricsRow, video_id)
            if row is None:
                return None
            return dict(row.values), [(float(r), float(v)) for r, v in row.curve]

    def _measured(self) -> list[tuple[VideoRow, MetricsRow]]:
        query = (
            select(VideoRow, MetricsRow)
            .join(MetricsRow, MetricsRow.video_id == VideoRow.id)
            .order_by(VideoRow.published_at.desc())
        )
        with Session(self._engine) as session:
            return [(v, m) for v, m in session.execute(query).all()]

    def observations(self) -> list[Observation]:
        return [
            Observation(
                video_id=v.id,
                arms=dict(v.arms),
                metrics=dict(m.values),
                published_at=v.published_at or v.created_at,
            )
            for v, m in self._measured()
        ]

    def curves(self) -> list[RetentionCurve]:
        return [
            RetentionCurve(v.duration, [(r, w) for r, w in m.curve]) for v, m in self._measured() if m.curve
        ]

    def drops(self, limit: int = 10) -> list[DropLine]:
        """The sentence each recent video lost the most viewers on, worst first."""
        found: list[DropLine] = []
        for video, m in self._measured()[:limit]:
            if not m.curve or not video.words:
                continue
            curve = RetentionCurve(video.duration, [(r, w) for r, w in m.curve])
            drop = explain_drop(curve, [WordTiming(**w) for w in video.words])
            if drop is not None:
                found.append(drop)
        return sorted(found, key=lambda d: -d.lost)


def _record(row: VideoRow) -> VideoRecord:
    return VideoRecord(
        id=row.id,
        title=row.title,
        format=row.format,
        arms=dict(row.arms),
        duration=row.duration,
        words=[WordTiming(**w) for w in row.words],
        output_path=row.output_path,
        platform_id=row.platform_id,
    )
