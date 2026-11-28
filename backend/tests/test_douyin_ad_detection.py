"""抖音带货/广告前置识别：结构标记提取、落库、流水线跳过与提示落盘。

纯函数（douyin_content.detect_ad_or_commerce / detect_ad_text）无网络依赖；
落库与跳过用隔离内存库验证，不触碰线上数据库。
"""
from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base
from app.models import Creator, Work
from monitor import jobs
from monitor.platforms.douyin_content import detect_ad_or_commerce, detect_ad_text


# ---------- 纯函数：结构标记 + 文案关键词 ----------

def test_detect_ad_text_keywords():
    assert detect_ad_text("点击下方小黄车购买")
    assert detect_ad_text("限时秒杀 优惠券")
    assert detect_ad_text(None) is False
    assert detect_ad_text("") is False
    assert detect_ad_text("今天天气不错") is False


def test_detect_is_ads_flag():
    ok, reason = detect_ad_or_commerce({"is_ads": True})
    assert ok and reason == "is_ads"


def test_detect_anchor_info_commerce_icon():
    ok, reason = detect_ad_or_commerce({
        "is_ads": False,
        "anchor_info": {"icon": {"url_list": ["https://cdn/ecombdstatic_anchor.png"]}},
    })
    assert ok and reason == "anchor_info"


def test_detect_anchors_goodguide_icon():
    ok, reason = detect_ad_or_commerce({
        "is_ads": False,
        "anchors": [{"icon": {"url_list": ["https://cdn/goodguide_anchor_icon_1.webp"]}}],
    })
    assert ok and reason == "anchors"


def test_detect_promotions_nonempty():
    ok, reason = detect_ad_or_commerce({"is_ads": False, "promotions": [{"id": "p1"}]})
    assert ok and reason == "promotions"


def test_detect_ad_text_via_desc():
    ok, reason = detect_ad_or_commerce({"is_ads": False, "desc": "点我橱窗 立即购买"})
    assert ok and reason == "ad_text"


def test_detect_normal_content_is_not_ads():
    ok, reason = detect_ad_or_commerce({
        "is_ads": False,
        "desc": "日常 vlog",
        "anchor_info": {"icon": {"url_list": ["https://cdn/normal_icon.png"]}},
        "anchors": [],
        "promotions": [],
    })
    assert not ok and reason == ""


def test_detect_missing_fields_not_ads():
    assert detect_ad_or_commerce({}) == (False, "")
    assert detect_ad_or_commerce(None) == (False, "")


# ---------- 落库：_upsert_creator_entries 持久化标记 ----------

def _inmemory_sessions():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def _creator(db, *, external_id: str) -> Creator:
    creator = Creator(
        platform="douyin", name="带货博主", external_id=external_id,
        profile_url="https://example.invalid",
    )
    db.add(creator)
    db.commit()
    return creator


def test_upsert_creator_entries_persists_ad_flags(monkeypatch):
    engine, sessions = _inmemory_sessions()
    with sessions() as db:
        creator = _creator(db, external_id="creator-ad")
        jobs._upsert_creator_entries(db, creator, [{
            "platform": "douyin",
            "external_id": "ad-work-1",
            "title": "小黄车好物",
            "url": "https://www.douyin.com/video/ad-work-1",
            "content_type": "video",
            "is_ads": True,
            "ad_reason": "is_ads",
        }])
        db.commit()
        work = db.query(Work).filter_by(external_id="ad-work-1").one()
        assert work.is_ads == 1
        assert work.ad_reason == "is_ads"
    engine.dispose()


def test_upsert_creator_entries_non_ads_defaults_zero(monkeypatch):
    engine, sessions = _inmemory_sessions()
    with sessions() as db:
        creator = _creator(db, external_id="creator-normal")
        jobs._upsert_creator_entries(db, creator, [{
            "platform": "douyin",
            "external_id": "normal-work-1",
            "title": "日常分享",
            "url": "https://www.douyin.com/video/normal-work-1",
            "content_type": "video",
            "is_ads": False,
            "ad_reason": "",
        }])
        db.commit()
        work = db.query(Work).filter_by(external_id="normal-work-1").one()
        assert work.is_ads == 0
        assert work.ad_reason is None
    engine.dispose()


# ---------- 流水线前置跳过 ----------

def _run_pipeline_with(monkeypatch, tmp_path, *, is_ads: int, ad_reason: str | None, title: str):
    engine, sessions = _inmemory_sessions()
    with sessions() as db:
        creator = _creator(db, external_id="creator-pipeline")
        work = Work(
            platform="douyin", external_id="ad-pipe-1", title=title,
            url="https://www.douyin.com/video/ad-pipe-1", creator_id=creator.id,
            source_type="monitor", status="QUEUED", content_type="video",
            is_ads=is_ads, ad_reason=ad_reason,
        )
        db.add(work)
        db.commit()
        work_id = work.id

    monkeypatch.setattr(jobs, "SessionLocal", sessions)
    monkeypatch.setattr(jobs.settings, "monitor_run_pipeline", True)
    monkeypatch.setattr(jobs.settings, "workbuddy_dir", tmp_path)
    monkeypatch.setattr(jobs, "_process_work", lambda *_a, **_kw: pytest.fail("带货作品不应进入下载流水线"))

    jobs.run_pipeline()

    with sessions() as db:
        refreshed = db.query(Work).filter_by(id=work_id).one()
        assert refreshed.status == "DONE"
        assert refreshed.last_error == "[广告/带货跳过] 已识别为带货或广告内容，跳过流水线"
    engine.dispose()
    return work_id


def test_run_pipeline_skips_is_ads_work(monkeypatch, tmp_path):
    work_id = _run_pipeline_with(monkeypatch, tmp_path, is_ads=1, ad_reason="anchor_info", title="普通标题")
    alert = tmp_path / "ad_alerts" / f"ad_alert_{work_id}.json"
    assert alert.exists()
    payload = json.loads(alert.read_text(encoding="utf-8"))
    assert payload["work_id"] == work_id
    assert payload["creator"] == "带货博主"
    assert payload["title"] == "普通标题"
    assert payload["reason"] == "anchor_info"
    assert payload["detected_at"]


def test_run_pipeline_skips_ad_text_work(monkeypatch, tmp_path):
    """仅标题命中带货关键词（is_ads=0）也应被前置识别并跳过。"""
    work_id = _run_pipeline_with(monkeypatch, tmp_path, is_ads=0, ad_reason=None, title="点击下方小黄车下单")
    payload = json.loads((tmp_path / "ad_alerts" / f"ad_alert_{work_id}.json").read_text(encoding="utf-8"))
    assert payload["reason"] == "ad_text"
