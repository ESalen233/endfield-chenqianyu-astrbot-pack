r"""Incremental Endfield official intelligence syncer + local Strata Qwen4 vision extractor.

Sources:
1. Official Website Version Calendar (https://endfield.hypergryph.com/ -> Calendar timeline images)
2. Bilibili Official Account @明日方舟终末地 (mid=1265652806, filters out lottery retweets)
3. Official Website Announcements (https://endfield.hypergryph.com/news + /news/<cid>)
4. Owner manual image uploads (/存终末地)

All data & original images are stored under ENDFIELD_KB_DIR (defaults to AstrBot plugin_data/astrbot_plugin_endfield_news/endfield_kb).
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import html as html_lib
import io
import json
import os
import re
import time
import urllib.parse
import urllib.request
from http.cookiejar import MozillaCookieJar
from pathlib import Path
from typing import Any

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

KB_ROOT = Path(os.environ.get("ENDFIELD_KB_DIR") or (Path(__file__).resolve().parent.parent.parent / "plugin_data" / "astrbot_plugin_endfield_news" / "endfield_kb"))
IMAGES_DIR = KB_ROOT / "images"
KB_FILE = KB_ROOT / "kb.json"

BILI_MID = "1265652806"
BILI_COOKIE_FILE = Path(os.environ.get("ENDFIELD_BILI_COOKIE_FILE", "")) if os.environ.get("ENDFIELD_BILI_COOKIE_FILE") else Path(__file__).resolve().parent / "cookies.txt"
STRATA_STATE_FILE = Path(os.path.expanduser(r"~\.strata\data\state.json"))
STRATA_API_BASE = os.environ.get("ENDFIELD_VISION_API_BASE", "http://127.0.0.1:47831/v1")

CALENDAR_KEYWORDS = (
    "版本日历", "日历", "活动日程", "时间表", "排期", "前瞻", "版本更新",
    "更新说明", "卡池", "寻访", "皮肤", "时装", "周年", "维护", "活动说明",
)


def _now_iso() -> str:
    tz = dt.timezone(dt.timedelta(hours=8))
    return dt.datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")


def _ts_to_str(ts: int | float | None) -> str:
    if not ts:
        return ""
    try:
        tz = dt.timezone(dt.timedelta(hours=8))
        return dt.datetime.fromtimestamp(int(ts), tz=tz).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def _short_hash(s: str, n: int = 8) -> str:
    return hashlib.sha256(s.encode("utf-8", errors="ignore")).hexdigest()[:n]


def _http_get(url: str, headers: dict[str, str] | None = None, timeout: int = 18) -> bytes:
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _load_bili_cookie() -> str:
    if not BILI_COOKIE_FILE.is_file():
        return ""
    cj = MozillaCookieJar()
    try:
        cj.load(str(BILI_COOKIE_FILE), ignore_discard=True, ignore_expires=True)
        return "; ".join(f"{c.name}={c.value}" for c in cj if "bilibili.com" in c.domain)
    except Exception:
        return ""


def _read_strata_api_key() -> str:
    env_key = (os.environ.get("ENDFIELD_VISION_API_KEY") or os.environ.get("STRATA_API_KEY") or "").strip()
    if env_key:
        return env_key
    if STRATA_STATE_FILE.is_file():
        try:
            raw = STRATA_STATE_FILE.read_text(encoding="utf-8")
            m = re.search(r'"apiKey"\s*:\s*"([^"]*)"', raw)
            if m:
                return m.group(1).strip()
        except Exception:
            pass
    return ""


def _get_loaded_strata_model(api_key: str) -> str | None:
    try:
        headers = {"User-Agent": UA}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        raw = _http_get(f"{STRATA_API_BASE}/models", headers=headers, timeout=5)
        data = json.loads(raw.decode("utf-8", errors="replace"))
        models = data.get("data") or []
        for m in models:
            if (m.get("status") or {}).get("value") == "loaded":
                return m.get("id")
        if models:
            return models[0].get("id")
    except Exception:
        return None
    return None


def load_kb() -> dict[str, Any]:
    KB_ROOT.mkdir(parents=True, exist_ok=True)
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    if KB_FILE.is_file():
        try:
            data = json.loads(KB_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), dict):
                return data
        except Exception:
            pass
    return {"version": 1, "last_sync_at": "", "last_sync_ts": 0, "items": {}}


def save_kb(kb: dict[str, Any]) -> None:
    KB_ROOT.mkdir(parents=True, exist_ok=True)
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    tmp = KB_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(kb, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(KB_FILE)


def _guess_ext(url: str, data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    m = re.search(r"\.(png|jpg|jpeg|webp)(?:\?|$)", url.lower())
    return f".{m.group(1)}" if m else ".jpg"


def _download_image(url: str, image_id: str, referer: str = "") -> str | None:
    if not url:
        return None
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    # Reuse existing file if already downloaded
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        cand = IMAGES_DIR / f"{image_id}{ext}"
        if cand.is_file() and cand.stat().st_size > 1024:
            return str(cand)
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
    try:
        data = _http_get(url, headers=headers, timeout=25)
        if len(data) < 1024:
            return None
        ext = _guess_ext(url, data)
        out = IMAGES_DIR / f"{image_id}{ext}"
        out.write_bytes(data)
        return str(out)
    except Exception:
        return None


def _encode_images_for_vision(image_path: str, is_calendar: bool = False) -> list[str]:
    """Prepare crisp JPEG data URL(s). Tall vertical posters/calendars are split into overlapping strips
    so small date badges (e.g. 11.25, 12.16) stay crystal clear for local Qwen4 Vision."""
    raw = Path(image_path).read_bytes()
    try:
        from PIL import Image as PILImage

        im = PILImage.open(io.BytesIO(raw))
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        w, h = im.size

        # Split tall vertical calendar/poster images into 3 overlapping horizontal bands
        if (is_calendar and h > 1600 and h > w * 1.1) or (h > 2200 and h > w * 1.4):
            num_bands = 3 if h >= 2200 else 2
            step = h / num_bands
            overlap = int(step * 0.08)
            urls: list[str] = []
            for i in range(num_bands):
                top = max(0, int(i * step) - (overlap if i > 0 else 0))
                bot = min(h, int((i + 1) * step) + (overlap if i < num_bands - 1 else 0))
                crop = im.crop((0, top, w, bot))
                cw, ch = crop.size
                max_side = 1600
                if max(cw, ch) > max_side:
                    scale = max_side / float(max(cw, ch))
                    crop = crop.resize((max(1, int(cw * scale)), max(1, int(ch * scale))), PILImage.Resampling.LANCZOS)
                buf = io.BytesIO()
                crop.save(buf, format="JPEG", quality=90)
                urls.append("data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
            return urls

        max_side = 1600 if is_calendar else 1400
        if max(w, h) > max_side:
            scale = max_side / float(max(w, h))
            im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), PILImage.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=88)
        return ["data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")]
    except Exception:
        mime = "image/png" if image_path.lower().endswith(".png") else "image/jpeg"
        b64 = base64.b64encode(raw).decode("ascii")
        return [f"data:{mime};base64,{b64}"]


def _maybe_stitch_calendar_images(merged_imgs: list[dict[str, Any]], sig: str, prev_imgs: dict[str, Any]) -> list[dict[str, Any]]:
    """If the official calendar consists of a narrow top timeline banner + main tall content image,
    stitch them vertically into one complete high-res image for clean QQ delivery and vision OCR."""
    if len(merged_imgs) != 2:
        return merged_imgs
    p1 = merged_imgs[0].get("local_path")
    p2 = merged_imgs[1].get("local_path")
    if not (p1 and p2 and Path(p1).is_file() and Path(p2).is_file()):
        return merged_imgs
    try:
        from PIL import Image as PILImage

        im1 = PILImage.open(p1)
        im2 = PILImage.open(p2)
        w1, h1 = im1.size
        w2, h2 = im2.size
        if h1 > 200 or h2 < 500:
            return merged_imgs
        full_id = f"cal_{sig[:6]}_full"
        old_full = prev_imgs.get(full_id)
        out_path = IMAGES_DIR / f"{full_id}.jpg"
        if old_full and old_full.get("local_path") and Path(old_full["local_path"]).is_file():
            return [old_full]
        # Scale top timeline to match main calendar width and stack vertically
        new_h1 = max(1, int(h1 * (w2 / float(w1))))
        top_resized = im1.convert("RGB").resize((w2, new_h1), PILImage.Resampling.LANCZOS)
        canvas = PILImage.new("RGB", (w2, new_h1 + h2), (255, 255, 255))
        canvas.paste(top_resized, (0, 0))
        canvas.paste(im2.convert("RGB"), (0, new_h1))
        canvas.save(out_path, format="JPEG", quality=92)
        return [
            {
                "image_id": full_id,
                "url": merged_imgs[1].get("url", ""),
                "local_path": str(out_path),
                "vision_summary": (old_full or {}).get("vision_summary", ""),
                "vision_done": bool((old_full or {}).get("vision_done", False)),
            }
        ]
    except Exception:
        return merged_imgs


def analyze_image_with_local_qwen4(
    image_path: str,
    context_title: str = "",
    is_calendar: bool = False,
) -> str | None:
    """Run local Strata Qwen4 Vision (free, CPU mmproj) to extract factual text/dates from an image."""
    if not image_path or not Path(image_path).is_file():
        return None
    api_key = _read_strata_api_key()
    model_id = _get_loaded_strata_model(api_key)
    if not model_id:
        return None

    data_urls = _encode_images_for_vision(image_path, is_calendar=is_calendar)
    multi_hint = (
        f"（以下共 {len(data_urls)} 张图是同一张长图从上到下的连续高清切片，请合并阅读并去重）"
        if len(data_urls) > 1
        else ""
    )
    if is_calendar:
        prompt = (
            f"这是《明日方舟：终末地》官方版本日历或活动排期图（关联标题：{context_title or '版本日历'}）{multi_hint}。"
            "请仔细看清每个横条左上角的红底小日期（如 11.25、12.02、12.09、12.16、12.23 等）以及精确标题，按分类（寻访/卡池、武器申领、新区域、限时活动、玩法/赛季）列出：\n"
            "1. 版本名称/版本号（如果图里有）\n"
            "2. 每一项寻访/卡池、武器申领、区域、活动、玩法的精确日期、名称、角色名或奖励\n"
            "要求：严格忠实于图片文字，看不清的不要编造，输出简洁清晰的结构化中文列表。"
        )
    else:
        prompt = (
            f"这是《明日方舟：终末地》官方发布的配图/海报（关联标题：{context_title or '官号动态'}）{multi_hint}。"
            "请提取图片中所有有价值的关键信息：标题、日期/时间、角色名/皮肤名/活动名、核心看点或文字公告内容。"
            "如果是纯装饰宣传图没有额外日期信息，用一两句话概括画面主体即可。不要编造。"
        )

    content_parts: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    for u in data_urls:
        content_parts.append({"type": "image_url", "image_url": {"url": u}})

    payload = {
        "model": model_id,
        "messages": [
            {
                "role": "user",
                "content": content_parts,
            }
        ],
        "temperature": 0.1,
        "max_tokens": 1100,
        "reasoning_effort": "off",
        "stream": False,
    }
    headers = {"Content-Type": "application/json", "User-Agent": UA}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        req = urllib.request.Request(
            f"{STRATA_API_BASE}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=90) as r:
            resp = json.loads(r.read().decode("utf-8", errors="replace"))
        msg = ((resp.get("choices") or [{}])[0]).get("message") or {}
        content = (msg.get("content") or "").strip()
        return content or None
    except Exception:
        return None


def _is_lottery_noise(item_type: str, text: str) -> bool:
    if item_type == "DYNAMIC_TYPE_FORWARD":
        if "中奖" in text and ("恭喜@" in text or "已私信通知" in text or "抽奖查看" in text):
            return True
    return False


def _looks_like_calendar(title: str, text: str) -> bool:
    blob = f"{title} {text}"
    return any(k in blob for k in ("版本日历", "活动日历", "日程", "排期", "前瞻", "版本更新说明"))


def fetch_official_calendar() -> list[dict[str, Any]]:
    """Extract pure-image version calendar(s) directly from https://endfield.hypergryph.com/."""
    results: list[dict[str, Any]] = []
    try:
        raw_html = _http_get("https://endfield.hypergryph.com/", timeout=18).decode("utf-8", errors="replace")
    except Exception:
        return results

    # Locate the __09-Calendar section
    idx = raw_html.find("__09-Calendar_calendarContainer")
    section = raw_html[idx : idx + 25000] if idx != -1 else raw_html
    img_urls = re.findall(r'src="(https://web\.hycdn\.cn/[^"]+\.(?:png|jpg|jpeg|webp))"', section)

    # Filter out tiny decorative title/icon PNGs if a timeline or upload image exists
    calendar_imgs: list[str] = []
    for u in img_urls:
        low = u.lower()
        if any(skip in low for skip in ("/title.", "icon", "arrow", "logo", "btn")):
            continue
        if u not in calendar_imgs:
            calendar_imgs.append(u)

    if not calendar_imgs:
        return results

    # Group official calendar images under a stable item keyed by combined URL hash
    sig = _short_hash("|".join(calendar_imgs), 10)
    item_id = f"calendar:{sig}"
    imgs = []
    for i, u in enumerate(calendar_imgs[:4], start=1):
        img_id = f"cal_{sig[:6]}_{i}"
        imgs.append({"image_id": img_id, "url": u, "referer": "https://endfield.hypergryph.com/"})

    results.append(
        {
            "id": item_id,
            "source": "官网版本日历",
            "title": "《明日方舟：终末地》官网最新版本日历",
            "published_at": _now_iso()[:16],
            "published_ts": int(time.time()),
            "url": "https://endfield.hypergryph.com/#calendar",
            "text": "来自终末地官网「版本日历」专区的最新官方纯图版本日历。",
            "is_calendar": True,
            "raw_images": imgs,
        }
    )
    return results


_WBI_MIXIN_KEY_ENC_TAB = (
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
)


def _get_bili_wbi_mixin_key() -> str:
    try:
        raw = _http_get("https://api.bilibili.com/x/web-interface/nav", timeout=10)
        wbi = (json.loads(raw.decode("utf-8", errors="replace")).get("data") or {}).get("wbi_img") or {}
        img_key = str(wbi.get("img_url") or "").rsplit("/", 1)[-1].split(".")[0]
        sub_key = str(wbi.get("sub_url") or "").rsplit("/", 1)[-1].split(".")[0]
        orig = img_key + sub_key
        if len(orig) >= 64:
            return "".join(orig[i] for i in _WBI_MIXIN_KEY_ENC_TAB)[:32]
    except Exception:
        pass
    return ""


def _sign_bili_wbi(params: dict[str, str], mixin_key: str) -> str:
    signed = dict(params)
    signed["wts"] = str(int(time.time()))
    cleaned = {
        k: re.sub(r"[!'()*]", "", str(v))
        for k, v in sorted(signed.items())
    }
    query = urllib.parse.urlencode(cleaned)
    w_rid = hashlib.md5((query + mixin_key).encode("utf-8")).hexdigest()
    return f"{query}&w_rid={w_rid}"


def _fetch_bili_space_page(
    offset: str,
    headers: dict[str, str],
    mixin_key: str = "",
) -> dict[str, Any]:
    params: dict[str, str] = {
        "host_mid": BILI_MID,
        "features": "itemOpusStyle,listOnlyfans",
    }
    if offset:
        params["offset"] = offset
    if mixin_key:
        qs = _sign_bili_wbi(params, mixin_key)
    else:
        qs = urllib.parse.urlencode(params)
    url = f"https://api.bilibili.com/x/polymer/web-dynamic/v1/feed/space?{qs}"
    raw = _http_get(url, headers=headers, timeout=18)
    return json.loads(raw.decode("utf-8", errors="replace"))


def fetch_bili_dynamics(max_items: int = 15, max_pages: int = 3) -> list[dict[str, Any]]:
    """Fetch official Bilibili dynamics from @明日方舟终末地, skipping lottery winner spam.

    Automatically falls back from cookie auth to WBI-signed / anonymous requests if a
    stale cookie triggers an empty feed or -352 risk-control response.
    """
    cookie = _load_bili_cookie()
    base_headers = {
        "Referer": f"https://space.bilibili.com/{BILI_MID}/dynamic",
        "Origin": "https://www.bilibili.com",
    }
    cookie_headers = dict(base_headers)
    if cookie:
        cookie_headers["Cookie"] = cookie

    strategies: list[tuple[dict[str, str], bool]] = []
    if cookie:
        strategies.append((cookie_headers, False))
        strategies.append((cookie_headers, True))
    strategies.append((base_headers, True))
    strategies.append((base_headers, False))

    active_headers = base_headers
    active_mixin = ""
    first_res: dict[str, Any] | None = None
    cached_mixin: str | None = None

    for hdrs, use_wbi in strategies:
        mixin = ""
        if use_wbi:
            if cached_mixin is None:
                cached_mixin = _get_bili_wbi_mixin_key()
            mixin = cached_mixin
            if not mixin:
                continue
        try:
            res = _fetch_bili_space_page("", hdrs, mixin_key=mixin)
        except Exception:
            continue
        if res.get("code") == 0 and ((res.get("data") or {}).get("items")):
            active_headers = hdrs
            active_mixin = mixin
            first_res = res
            break

    if not first_res:
        return []

    collected: list[dict[str, Any]] = []
    offset = ""
    for page_idx in range(max_pages):
        if page_idx == 0:
            res = first_res
        else:
            try:
                res = _fetch_bili_space_page(offset, active_headers, mixin_key=active_mixin)
            except Exception:
                break
            if res.get("code") != 0:
                break
        data = res.get("data") or {}
        items = data.get("items") or []
        if not items:
            break

        for it in items:
            dyn_id = str(it.get("id_str") or "")
            dyn_type = str(it.get("type") or "")
            mods = it.get("modules") or {}
            author = mods.get("module_author") or {}
            pub_ts = int(author.get("pub_ts") or 0)
            dyn = mods.get("module_dynamic") or {}
            major = dyn.get("major") or {}
            desc_text = ((dyn.get("desc") or {}).get("text") or "").strip()

            title = ""
            body_parts: list[str] = []
            pic_urls: list[str] = []

            if major.get("opus"):
                opus = major["opus"]
                title = (opus.get("title") or "").strip()
                stxt = ((opus.get("summary") or {}).get("text") or "").strip()
                if stxt:
                    body_parts.append(stxt)
                for p in opus.get("pics") or []:
                    if p.get("url"):
                        pic_urls.append(p["url"])
            elif major.get("draw"):
                for p in (major["draw"].get("items") or []):
                    if p.get("src"):
                        pic_urls.append(p["src"])
            elif major.get("archive"):
                arc = major["archive"]
                title = (arc.get("title") or "").strip()
                if arc.get("desc"):
                    body_parts.append(str(arc["desc"]).strip())
                if arc.get("cover"):
                    pic_urls.append(arc["cover"])
            elif major.get("article"):
                art = major["article"]
                title = (art.get("title") or "").strip()
                if art.get("desc"):
                    body_parts.append(str(art["desc"]).strip())
                for c in art.get("covers") or []:
                    if c:
                        pic_urls.append(c)

            if desc_text and desc_text not in "\n".join(body_parts):
                body_parts.insert(0, desc_text)

            full_text = "\n".join(p for p in body_parts if p).strip()
            if _is_lottery_noise(dyn_type, full_text):
                continue
            if not title:
                first_line = full_text.splitlines()[0] if full_text else f"B站动态 {dyn_id}"
                title = first_line[:60]

            raw_images = []
            for idx, u in enumerate(pic_urls[:4], start=1):
                if u.startswith("//"):
                    u = "https:" + u
                raw_images.append(
                    {
                        "image_id": f"bili_{dyn_id[-8:]}_{idx}",
                        "url": u,
                        "referer": "https://www.bilibili.com/",
                    }
                )

            collected.append(
                {
                    "id": f"bili:{dyn_id}",
                    "source": "B站官号(@明日方舟终末地)",
                    "title": title,
                    "published_at": _ts_to_str(pub_ts) or str(author.get("pub_time") or ""),
                    "published_ts": pub_ts,
                    "url": f"https://t.bilibili.com/{dyn_id}",
                    "text": full_text[:3000],
                    "is_calendar": _looks_like_calendar(title, full_text),
                    "raw_images": raw_images,
                }
            )
            if len(collected) >= max_items:
                return collected

        offset = str(data.get("offset") or "")
        if not offset or not data.get("has_more"):
            break

    return collected


def _extract_official_article_text(detail_html: str) -> tuple[str, list[str]]:
    unesc = detail_html.replace('\\"', '"')
    # Extract clean paragraph texts
    ps = re.findall(r"<p[^>]*>(.*?)</p>", detail_html, flags=re.DOTALL)
    lines: list[str] = []
    seen = set()
    for p in ps:
        txt = html_lib.unescape(re.sub(r"<[^>]+>", "", p)).strip()
        txt = re.sub(r"\s+", " ", txt)
        if not txt or len(txt) < 2:
            continue
        # Skip header nav text blob
        if "首页干员情报世界观资料" in txt or "鹰角支付中心" in txt:
            continue
        if txt not in seen:
            seen.add(txt)
            lines.append(txt)
    body = "\n".join(lines)[:3200]
    imgs = sorted(set(re.findall(r"https://web\.hycdn\.cn/upload/image/[^\"'\\\s<>]+\.(?:png|jpg|jpeg|webp)", unesc)))
    return body, imgs[:4]


def fetch_official_news(existing_ids: set[str], max_items: int = 10) -> list[dict[str, Any]]:
    """Fetch official announcements from https://endfield.hypergryph.com/news."""
    results: list[dict[str, Any]] = []
    try:
        raw = _http_get("https://endfield.hypergryph.com/news", timeout=18).decode("utf-8", errors="replace")
    except Exception:
        return results

    unesc = raw.replace('\\"', '"')
    pattern = re.compile(
        r'\{"cid":"(\d+)","tab":"([^"]*)","sticky":(true|false),"title":"([^"]+)","author":"[^"]*","displayTime":(\d+),"cover":"([^"]*)","extraCover":"[^"]*","brief":"([^"]*)"\}'
    )
    seen_cids: set[str] = set()
    for m in pattern.finditer(unesc):
        cid, tab, _sticky, title, ts_str, cover, brief = m.groups()
        if cid in seen_cids:
            continue
        seen_cids.add(cid)
        item_id = f"web:{cid}"
        pub_ts = int(ts_str)
        url = f"https://endfield.hypergryph.com/news/{cid}"

        # Only fetch detail page if this announcement is new
        body_text = html_lib.unescape(brief)
        img_urls: list[str] = [cover] if cover else []
        if item_id not in existing_ids:
            try:
                det_html = _http_get(url, timeout=15).decode("utf-8", errors="replace")
                full_body, det_imgs = _extract_official_article_text(det_html)
                if len(full_body) > len(body_text):
                    body_text = full_body
                for u in det_imgs:
                    if u not in img_urls:
                        img_urls.append(u)
            except Exception:
                pass

        raw_images = [
            {
                "image_id": f"web_{cid}_{i}",
                "url": u,
                "referer": "https://endfield.hypergryph.com/",
            }
            for i, u in enumerate(img_urls[:3], start=1)
        ]

        results.append(
            {
                "id": item_id,
                "source": "终末地官网公告",
                "title": html_lib.unescape(title),
                "published_at": _ts_to_str(pub_ts),
                "published_ts": pub_ts,
                "url": url,
                "text": body_text[:3200],
                "is_calendar": _looks_like_calendar(title, body_text),
                "raw_images": raw_images,
            }
        )
        if len(results) >= max_items:
            break

    return results


def sync_endfield_kb(max_vision_per_sync: int = 6) -> dict[str, Any]:
    """Run incremental sync across all 3 official sources + local Strata Qwen4 vision parsing."""
    kb = load_kb()
    items: dict[str, Any] = kb["items"]
    existing_ids = set(items.keys())

    fetched: list[dict[str, Any]] = []
    source_counts = {"calendar": 0, "bili": 0, "web": 0}

    cal_items = fetch_official_calendar()
    source_counts["calendar"] = len(cal_items)
    fetched.extend(cal_items)

    bili_items = fetch_bili_dynamics(max_items=15, max_pages=3)
    source_counts["bili"] = len(bili_items)
    fetched.extend(bili_items)

    web_items = fetch_official_news(existing_ids=existing_ids, max_items=10)
    source_counts["web"] = len(web_items)
    fetched.extend(web_items)

    added_items = 0
    downloaded_images = 0

    for rec in fetched:
        iid = rec["id"]
        prev = items.get(iid)
        prev_imgs = {im["image_id"]: im for im in (prev.get("images") or [])} if prev else {}

        merged_imgs = []
        cal_full_id = f"cal_{iid.split(':', 1)[1][:6]}_full" if (rec["source"] == "官网版本日历" and iid.startswith("calendar:")) else ""
        old_cal_full = prev_imgs.get(cal_full_id) if cal_full_id else None
        if old_cal_full and old_cal_full.get("local_path") and Path(old_cal_full["local_path"]).is_file():
            merged_imgs = [old_cal_full]
        else:
            for rim in rec.get("raw_images") or []:
                img_id = rim["image_id"]
                old = prev_imgs.get(img_id)
                if old and old.get("local_path") and Path(old["local_path"]).is_file():
                    merged_imgs.append(old)
                    continue
                local_path = _download_image(rim["url"], img_id, referer=rim.get("referer", ""))
                if local_path:
                    downloaded_images += 1
                merged_imgs.append(
                    {
                        "image_id": img_id,
                        "url": rim["url"],
                        "local_path": local_path or "",
                        "vision_summary": (old or {}).get("vision_summary", ""),
                        "vision_done": bool((old or {}).get("vision_done", False)),
                    }
                )

            if rec["source"] == "官网版本日历" and iid.startswith("calendar:"):
                merged_imgs = _maybe_stitch_calendar_images(merged_imgs, iid.split(":", 1)[1], prev_imgs)

        if not prev:
            added_items += 1
            items[iid] = {
                "id": iid,
                "source": rec["source"],
                "title": rec["title"],
                "published_at": rec["published_at"],
                "published_ts": rec["published_ts"],
                "url": rec["url"],
                "text": rec["text"],
                "is_calendar": bool(rec["is_calendar"]),
                "images": merged_imgs,
            }
        else:
            # Update text if newly fetched is richer, keep existing vision summaries
            if len(rec.get("text") or "") > len(prev.get("text") or ""):
                prev["text"] = rec["text"]
            prev["images"] = merged_imgs

    # Run local Strata Qwen4 Vision on NEW unparsed images (prioritize calendars, then newest Bilibili/Web images)
    vision_analyzed = 0
    vision_candidates: list[tuple[int, int, dict[str, Any], dict[str, Any]]] = []
    for it in items.values():
        is_cal = bool(it.get("is_calendar")) or it.get("source") == "官网版本日历"
        ts = int(it.get("published_ts") or 0)
        for idx, im in enumerate(it.get("images") or []):
            if im.get("vision_done") or not im.get("local_path") or not Path(im["local_path"]).is_file():
                continue
            # Always prioritize calendar images (priority 0), then B站官号 (1), then 官网首图 (2)
            if is_cal:
                prio = 0
            elif "B站" in str(it.get("source", "")) and idx == 0:
                prio = 1
            elif idx == 0:
                prio = 2
            else:
                prio = 3
            vision_candidates.append((prio, -ts, it, im))

    vision_candidates.sort(key=lambda x: (x[0], x[1]))

    for prio, _neg_ts, it, im in vision_candidates:
        if vision_analyzed >= max_vision_per_sync:
            break
        # Skip non-calendar secondary images automatically to keep sync fast
        if prio >= 3:
            continue
        is_cal = bool(it.get("is_calendar")) or it.get("source") == "官网版本日历"
        summary = analyze_image_with_local_qwen4(
            im["local_path"],
            context_title=it.get("title", ""),
            is_calendar=is_cal,
        )
        if summary:
            im["vision_summary"] = summary
            im["vision_done"] = True
            vision_analyzed += 1

    kb["last_sync_at"] = _now_iso()
    kb["last_sync_ts"] = int(time.time())
    save_kb(kb)

    return {
        "ok": True,
        "last_sync_at": kb["last_sync_at"],
        "total_items": len(items),
        "added_items": added_items,
        "downloaded_images": downloaded_images,
        "vision_analyzed": vision_analyzed,
        "source_counts": source_counts,
    }


def add_manual_image(image_path: str, title: str = "主人投喂的终末地版本日历/情报图") -> dict[str, Any]:
    """Save a manual owner-uploaded image (e.g. version calendar) into KB and parse via local Qwen4 Vision."""
    kb = load_kb()
    src = Path(image_path)
    if not src.is_file():
        return {"ok": False, "error": "图片文件不存在"}
    data = src.read_bytes()
    h = hashlib.sha256(data).hexdigest()[:8]
    ext = _guess_ext(src.name, data)
    img_id = f"manual_{h}"
    dst = IMAGES_DIR / f"{img_id}{ext}"
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)

    is_cal = True  # Manual uploads via /存终末地 are usually version calendars/posters
    summary = analyze_image_with_local_qwen4(str(dst), context_title=title, is_calendar=is_cal)
    item_id = f"manual:{h}"
    kb["items"][item_id] = {
        "id": item_id,
        "source": "主人手动录入",
        "title": title or f"终末地版本日历 ({_now_iso()[:10]})",
        "published_at": _now_iso()[:16],
        "published_ts": int(time.time()),
        "url": "",
        "text": f"主人手动录入的终末地情报/版本日历图片：{title}",
        "is_calendar": True,
        "images": [
            {
                "image_id": img_id,
                "url": "",
                "local_path": str(dst),
                "vision_summary": summary or "",
                "vision_done": bool(summary),
            }
        ],
    }
    save_kb(kb)
    return {"ok": True, "image_id": img_id, "summary": summary or "(本地视觉暂未解析，已保存原图)"}


def find_image_by_id(image_id: str) -> dict[str, Any] | None:
    kb = load_kb()
    target = (image_id or "").strip()
    for it in kb["items"].values():
        for im in it.get("images") or []:
            if im.get("image_id") == target:
                return {"item": it, "image": im}
    return None


def pick_auto_send_image(query: str = "", user_msg: str = "") -> dict[str, Any] | None:
    """Decide whether to automatically push a primary official image along with query_endfield_info.
    - Always pushes the latest official version calendar image when user asks about 版本日历/日历/排期/日程/时间表.
    - Pushes the top matching post image when user explicitly asks for 图/原图/海报/立绘.
    """
    combined = f"{user_msg} {query}".strip().lower()
    if not combined:
        return None
    want_calendar = any(k in combined for k in ("日历", "排期", "日程", "时间表"))
    want_image = any(k in combined for k in ("发图", "原图", "海报", "立绘", "图片", "发张图", "发一下图", "发给我看"))
    if not (want_calendar or want_image):
        return None

    kb = load_kb()
    items = list(kb["items"].values())
    if not items:
        return None

    if want_calendar:
        # Prefer official website stitched full calendar or owner manual calendar upload
        cal_items = [
            it
            for it in items
            if (it.get("source") in ("官网版本日历", "主人手动录入") or str(it.get("id", "")).startswith("calendar:"))
            and any(im.get("local_path") and Path(im["local_path"]).is_file() for im in (it.get("images") or []))
        ]
        if cal_items:
            cal_items.sort(key=lambda x: int(x.get("published_ts") or 0), reverse=True)
            top = cal_items[0]
            for im in top.get("images") or []:
                if im.get("local_path") and Path(im["local_path"]).is_file():
                    return {"item": top, "image": im}

    # Fallback: best keyword-matched item that has a local image
    tokens = [t for t in re.split(r"[\s,，。？！?!、/]+", combined) if len(t) >= 2]
    best = None
    best_score = (-1, 0)
    for it in items:
        valid_imgs = [im for im in (it.get("images") or []) if im.get("local_path") and Path(im["local_path"]).is_file()]
        if not valid_imgs:
            continue
        blob = " ".join(
            [
                str(it.get("title") or ""),
                str(it.get("text") or ""),
                " ".join(str(im.get("vision_summary") or "") for im in valid_imgs),
            ]
        ).lower()
        sc = sum(5 for tok in tokens if tok in blob)
        key = (sc, int(it.get("published_ts") or 0))
        if key > best_score:
            best_score = key
            best = {"item": it, "image": valid_imgs[0]}
    return best


def search_kb(
    query: str = "",
    include_calendar: bool = True,
    limit: int = 5,
    omit_vision_image_ids: set[str] | None = None,
) -> str:
    """Search local Endfield KB and return concise structured context with image_ids for tool use."""
    kb = load_kb()
    items = list(kb["items"].values())
    if not items:
        return "终末地情报库目前为空，请先执行 /更新终末地 同步最新官方动态。"

    q = (query or "").strip().lower()
    tokens = [t for t in re.split(r"[\s,，。？！?!、/]+", q) if len(t) >= 1]

    def score_item(it: dict[str, Any]) -> tuple[int, int]:
        blob = " ".join(
            [
                str(it.get("title") or ""),
                str(it.get("text") or ""),
                " ".join(str(im.get("vision_summary") or "") for im in (it.get("images") or [])),
            ]
        ).lower()
        sc = 0
        if q and q in blob:
            sc += 20
        for tok in tokens:
            if tok in blob:
                sc += 5
        if include_calendar and it.get("is_calendar"):
            if not tokens or any(k in q for k in ("日历", "版本", "活动", "时间", "排期", "卡池", "最新", "更新", "皮肤")):
                sc += 12
        return (sc, int(it.get("published_ts") or 0))

    items.sort(key=score_item, reverse=True)
    # If query had keywords and top score > 0, prefer matched items; else return latest
    if tokens and score_item(items[0])[0] > 0:
        picked = [it for it in items if score_item(it)[0] > 0][: max(1, min(limit, 8))]
    else:
        picked = sorted(items, key=lambda x: int(x.get("published_ts") or 0), reverse=True)[: max(1, min(limit, 8))]

    # Always make sure at least one version calendar item is included when requested
    if include_calendar and not any(it.get("is_calendar") for it in picked):
        cals = [it for it in items if it.get("is_calendar")]
        if cals:
            cals.sort(key=lambda x: int(x.get("published_ts") or 0), reverse=True)
            picked.insert(0, cals[0])

    lines = [f"【终末地本地情报库】（最近同步：{kb.get('last_sync_at') or '未知'}，共 {len(items)} 条）"]
    for idx, it in enumerate(picked, start=1):
        lines.append(
            f"\n[{idx}] {it.get('title')} | 来源：{it.get('source')} | 时间：{it.get('published_at')}"
        )
        if it.get("url"):
            lines.append(f"链接：{it['url']}")
        txt = (it.get("text") or "").strip()
        if txt:
            lines.append(f"正文：{txt[:700]}")
        for im in it.get("images") or []:
            has_file = bool(im.get("local_path") and Path(im["local_path"]).is_file())
            if has_file:
                tag = f"可发原图 image_id={im['image_id']}"
            else:
                tag = f"图片 {im['image_id']}（未落盘）"
            vs = (im.get("vision_summary") or "").strip()
            if omit_vision_image_ids and im.get("image_id") in omit_vision_image_ids:
                lines.append(f"- [{tag}]（高清原图已直接发给对方，无需复述或总结此图内容）")
            elif vs:
                # Strip markdown bold markers so QQ plain-text chat stays clean and natural
                vs_clean = vs.replace("**", "").replace("### ", "").replace("## ", "")
                lines.append(f"- [{tag}] 图片解析内容：\n{vs_clean[:900]}")
            elif has_file:
                lines.append(f"- [{tag}]（尚未解析文字，可直接发原图给群友看）")

    lines.append(
        "\n提示：回复时请用自然纯文本口语（不要用 ** 等 Markdown 粗体符号）。如需额外发送某张官号配图或海报，调用 send_endfield_image(image_id=...)。"
    )
    return "\n".join(lines)


if __name__ == "__main__":
    import sys

    res = sync_endfield_kb(max_vision_per_sync=6)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if len(sys.argv) > 1:
        print("\n--- SEARCH TEST ---")
        print(search_kb(" ".join(sys.argv[1:])))
