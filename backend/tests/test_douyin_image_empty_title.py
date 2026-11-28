"""抖音图文空标题（title=''）作品必须能走 download_and_checkpoint 正常落盘。

背景：抖音图文作品 desc 为空时 title=''，download_and_checkpoint 走到
build_archive_metadata 的 chosen_identity(title, required=True) 会抛
ValueError("Archive metadata requires title")，导致图集已下载、manifest 已写，
却整体被标 FAILED（线上 work_id=17500）。修复：空标题回退为 "untitled"。
"""
from __future__ import annotations

import json
from pathlib import Path

from app.models import ArchiveEntry, Work
from monitor import jobs
from monitor.pipeline import douyin_images
from monitor.pipeline.download_result import DownloadResult, MediaFile


def _make_douyin_image_work(db, *, title: str) -> Work:
    work = Work(
        platform="douyin",
        external_id="empty-title-image-1",
        title=title,
        url="https://www.douyin.com/video/empty-title-image-1",
        source_type="monitor",
        status="QUEUED",
        content_type="image",
        published_at="2026-11-28T03:51:00Z",
        published_time_source="douyin_mediacrawler_create_time",
        published_time_precision="second",
        published_time_timezone="UTC",
    )
    db.add(work)
    db.commit()
    return work


def _stub_douyin_images(monkeypatch) -> None:
    """用已落盘的图集结果替代真实 F2/CDN 下载，避免任何网络与账号依赖。"""

    def _fake(work, images_dir, *, registered_files=()):
        images_dir = Path(images_dir)
        images_dir.mkdir(parents=True, exist_ok=True)
        image = images_dir / "douyin-image-1.webp"
        image.write_bytes(b"\xff\xd8\xff" + b"x" * 64)
        source_url = "https://p3-pc-sign.douyinpic.com/example.webp"
        work.media_urls = json.dumps([source_url], ensure_ascii=False)
        manifest = images_dir / "douyin_images_manifest.json"
        manifest.write_text(
            json.dumps({
                "aweme_id": work.external_id,
                "images": [{"file": "douyin-image-1.webp", "source_url": source_url}],
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        return manifest, DownloadResult(
            "downloaded",
            (MediaFile(path=image, size_bytes=image.stat().st_size, media_type="image"),),
            "2026-11-28T04:00:00Z",
        )

    monkeypatch.setattr(douyin_images, "download_douyin_images_with_result", _fake)


def test_douyin_image_empty_title_downloads_and_checkpoints(db, monkeypatch):
    work = _make_douyin_image_work(db, title="")
    _stub_douyin_images(monkeypatch)
    monkeypatch.setattr(jobs, "_sync_checkpoint_after_commit", lambda *_args: None)

    checkpoint = jobs.download_and_checkpoint(db, work)

    db.refresh(work)
    assert checkpoint.manifest_path is not None
    assert work.media_path
    assert work.downloaded_at
    assert work.status == "DOWNLOADING"  # 下载检查点成功返回，不抛 ValueError
    entry = db.query(ArchiveEntry).filter_by(work_id=work.id).one()
    assert entry.title == "untitled"
