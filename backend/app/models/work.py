"""works — 作品（核心状态机）。UNIQUE(platform, external_id) 跨来源幂等去重。"""
from __future__ import annotations

from sqlalchemy import ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.utils.timeutil import now_iso


class Work(Base):
    __tablename__ = "works"
    __table_args__ = (
        UniqueConstraint("platform", "external_id", name="uq_works_platform_external"),
        Index("ix_works_status", "status"),
        Index("ix_works_group_id", "group_id"),
        Index("ix_works_creator_id", "creator_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    creator_id: Mapped[int | None] = mapped_column(
        ForeignKey("creators.id", ondelete="SET NULL"), nullable=True
    )
    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    published_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Publication provenance is filled only by a successful source response.
    # Historical rows remain NULL until a later verified refresh.
    published_time_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_time_precision: Mapped[str | None] = mapped_column(String(20), nullable=True)
    published_time_timezone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_checked_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Historical rows have no reliable download receipt; keep this separate from created_at.
    downloaded_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    download_time_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, default="monitor")
    # v0.4：内容类型（video/image/text，默认 video 兼容既有数据）+ 媒体直链清单（JSON，图文/视频分流用）
    content_type: Mapped[str] = mapped_column(String(10), nullable=False, default="video")
    media_urls: Mapped[str | None] = mapped_column(Text, nullable=True)
    # v0.6：作品封面图（原平台封面 URL，前端列表展示）
    cover_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    # v0.9：抖音带货/广告前置识别（1=带货或广告，跳过下载流水线）；ad_reason 记录触发原因
    is_ads: Mapped[int] = mapped_column(nullable=False, default=0)
    ad_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="NEW")
    task_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    media_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    frame_manifest_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    note_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("groups.id", ondelete="SET NULL"), nullable=True
    )
    retry_count: Mapped[int] = mapped_column(nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # v0.7：个人来源下载的跨进程原子认领（认领时间 + 认领进程 PID）。
    # DOWNLOADING 且认领过期/进程已死才可安全恢复；NULL 表示非认领（既有全局流水线）。
    download_claimed_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    download_claim_pid: Mapped[int | None] = mapped_column(nullable=True)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=now_iso)
    updated_at: Mapped[str] = mapped_column(Text, nullable=False, default=now_iso, onupdate=now_iso)

    creator = relationship("Creator", lazy="joined")
    group = relationship("Group", lazy="joined")
    tags = relationship("Tag", secondary="work_tags", lazy="selectin")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Work id={self.id} platform={self.platform} status={self.status}>"
