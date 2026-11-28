"""抖音作品类型判定（视频 / 图文）与带货/广告前置识别的唯一实现，供各抓取/导入入口共用。

判型真值来自抓取产物 `data/douyin/<sec_uid>/pages/page_0*.json` 的 `aweme_list`
（creator_id=4 共 174 条逐条核验：167 视频 + 7 图文）：

- 图文：`aweme_type=68`，`media_type ∈ {2, 42}`，`images` 非空（1/3/8 张）
- 视频：`aweme_type=0`，`media_type=4`，`images` 为空/缺失，`video.play_addr.url_list` 有值

注意：图文条目同样带 `video.play_addr`（抖音把图集合成幻灯片视频），
因此**禁止**用 `play_addr` 判型；`duration=0` 也只是辅助信号。

判定优先级（有正向图文信号才判图文）：
1. `images` 是非空列表 → image（权威信号，压过 `play_addr`）
2. `aweme_type == 68` → image
3. `media_type ∈ {2, 42}` → image
4. 其余一律 video

缺失/非法字段的回退：字段缺失、类型不符（如 `images` 是 None 或字典、
`media_type` 是字符串）时信号不成立，按 video 处理——这是更保守的回退，
避免把正常视频误判成图文（图文误判最坏只是走了视频下载路径）。

带货/广告前置识别（`detect_ad_or_commerce`）：
- 结构标记：`is_ads` 为真、`anchor_info`/`anchors` 锚点图标命中
  `goodguide_anchor_icon` / `ecombdstatic`（抖音商品锚点图标 CDN 特征）、
  `promotions` 非空；
- 文案标记：标题/desc 含明确带货关键词。
只有正向信号才判带货/广告，缺失/非法字段一律按普通作品处理。
"""
from __future__ import annotations

IMAGE_AWEME_TYPES = frozenset({68})
IMAGE_MEDIA_TYPES = frozenset({2, 42})

# 抖音商品/带货锚点图标的 CDN 特征（anchor_info.icon.url_list / extra 命中即判带货）
_ANCHOR_COMMERCE_MARKERS = ("goodguide_anchor_icon", "ecombdstatic")

# 标题/文案中的明确带货关键词（只有强信号才纳入，避免误伤普通作品）
_AD_TEXT_KEYWORDS = (
    "小黄车",
    "购物车",
    "橱窗",
    "商品链接",
    "带货",
    "下单",
    "秒杀",
    "优惠券",
    "团购",
    "限时抢购",
    "点击购买",
    "立即购买",
)


def infer_content_type(aweme) -> str:
    """按真值字段优先级判定抖音作品是 "video" 还是 "image"。"""
    if not isinstance(aweme, dict):
        return "video"
    images = aweme.get("images")
    if isinstance(images, list) and images:
        return "image"
    if aweme.get("aweme_type") == 68:
        return "image"
    media_type = aweme.get("media_type")
    if isinstance(media_type, int) and media_type in IMAGE_MEDIA_TYPES:
        return "image"
    return "video"


def detect_ad_text(text) -> bool:
    """标题/文案是否含明确带货关键词（供流水线对已落库作品做前置识别）。"""
    if not isinstance(text, str) or not text:
        return False
    haystack = text.casefold()
    return any(keyword in haystack for keyword in _AD_TEXT_KEYWORDS)


def _anchor_is_commerce(anchor) -> bool:
    """单条 anchor_info / anchors 项是否命中商品锚点图标特征。"""
    if not isinstance(anchor, dict):
        return False
    icon = anchor.get("icon")
    urls = icon.get("url_list") if isinstance(icon, dict) else None
    if not isinstance(urls, list):
        urls = []
    for url in urls:
        if isinstance(url, str) and any(marker in url for marker in _ANCHOR_COMMERCE_MARKERS):
            return True
    extra = anchor.get("extra")
    if isinstance(extra, str) and any(marker in extra for marker in _ANCHOR_COMMERCE_MARKERS):
        return True
    return False


def detect_ad_or_commerce(aweme) -> tuple[bool, str]:
    """带货/广告前置识别：返回 (是否带货/广告, 触发原因)。

    结构标记优先（is_ads / 商品锚点图标 / promotions），其次标题/desc 文案关键词。
    无任何正向信号返回 (False, "")。缺失/非法字段不成立信号。
    """
    if not isinstance(aweme, dict):
        return False, ""
    if bool(aweme.get("is_ads")):
        return True, "is_ads"
    if _anchor_is_commerce(aweme.get("anchor_info")):
        return True, "anchor_info"
    anchors = aweme.get("anchors")
    if isinstance(anchors, list) and any(_anchor_is_commerce(a) for a in anchors):
        return True, "anchors"
    promotions = aweme.get("promotions")
    if isinstance(promotions, list) and promotions:
        return True, "promotions"
    if detect_ad_text(aweme.get("desc")):
        return True, "ad_text"
    return False, ""
