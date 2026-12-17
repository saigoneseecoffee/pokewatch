#!/usr/bin/env python3
"""PokéWatch — kiểm tra hàng Pokémon TCG quanh South Shore/Quincy và báo về Discord.

Chạy:  python pokewatch.py          (chạy thật, báo hàng mới)
       python pokewatch.py --test   (gửi báo cáo từng nguồn về Discord, không lưu trạng thái)
Biến môi trường: DISCORD_WEBHOOK (bắt buộc), BESTBUY_API_KEY (tuỳ chọn)
"""
from __future__ import annotations

import html
import json
import logging
import os
import random
import re
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
import yaml

ROOT = Path(__file__).resolve().parent
STATE_PATH = ROOT / "state.json"   # đổi bằng --state
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
log = logging.getLogger("pokewatch")

COLORS = {"target": 0xCC0000, "bestbuy": 0x0046BE, "walmart": 0x0071CE, "costco": 0x005DAA,
          "cvs": 0xB80000, "feed": 0xFFCB05, "page": 0x6A5ACD, "system": 0x808080}


# ---------------------------------------------------------------- helpers
class Blocked(Exception):
    """Trang chặn bot (403/429/captcha)."""


class SkipSource(Exception):
    """Nguồn chưa cấu hình — bỏ qua, không tính là lỗi."""


def now() -> datetime:
    return datetime.now(timezone.utc)


def dig(obj, *path, default=None):
    for p in path:
        if isinstance(obj, dict):
            obj = obj.get(p)
        elif isinstance(obj, list) and isinstance(p, int) and -len(obj) <= p < len(obj):
            obj = obj[p]
        else:
            return default
        if obj is None:
            return default
    return obj


def norm(s: str | None) -> str:
    s = html.unescape(s or "").lower()
    s = s.replace("é", "e").replace("’", "'")
    return re.sub(r"[-‐–—]", " ", s)


def has_word(text: str, word: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", text) is not None


BLOCK_RE = re.compile(r"robot or human|captcha|access denied|px-captcha|are you a robot|request blocked", re.I)


def get(s: requests.Session, url: str, **kw) -> requests.Response:
    r = s.get(url, timeout=20, **kw)
    if r.status_code in (401, 403, 429) or BLOCK_RE.search(r.text[:6000] if r.text else ""):
        raise Blocked(f"HTTP {r.status_code} từ {url.split('?')[0]}")
    r.raise_for_status()
    return r


def get_json(s, url, **kw):
    return get(s, url, **kw).json()


class Matcher:
    def __init__(self, cfg: dict):
        self.must = [norm(w) for w in cfg.get("must_contain_any", [])]
        self.include = [norm(w) for w in cfg.get("include", [])]
        self.exclude = [norm(w) for w in cfg.get("exclude", [])]

    def ok(self, title: str | None) -> bool:
        t = norm(title)
        if self.must and not any(m in t for m in self.must):
            return False
        if any(has_word(t, x) or (" " not in x and x in t) for x in self.exclude):
            return False
        return any(has_word(t, k) for k in self.include)


class Area:
    def __init__(self, cfg: dict):
        self.zip = str(cfg["center_zip"])
        self.radius = int(cfg.get("radius_miles", 25))
        self.towns = {t.strip().lower() for t in cfg.get("towns", [])}

    def ok(self, city: str | None) -> bool:
        if not self.towns or not city:
            return True
        return city.strip().lower() in self.towns


@dataclass
class Ctx:
    s: requests.Session
    match: Matcher
    area: Area
    state: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)


def hit(key, retailer, title, where="", status="Có hàng", url="", price=None, kind="stock", detail=""):
    return {"key": key, "retailer": retailer, "title": title, "where": where, "status": status,
            "url": url, "price": price, "kind": kind, "detail": detail}


# ---------------------------------------------------------------- Target
TGT_KEY = "9f36aeafbe60771e321a7cc95a78140772ab3e96"   # key công khai mà target.com dùng
RS = "https://redsky.target.com/redsky_aggregations/v1/web"


def src_target(cfg, ctx: Ctx):
    s, area = ctx.s, ctx.area
    vid = "%032X" % random.getrandbits(128)
    store_id = ""
    cache = ctx.state.setdefault("target_cache", {})
    fresh = cache.get("ts", "") >= (now() - timedelta(hours=float(cfg.get("search_every_hours", 6)))).isoformat()
    try:
        if fresh and cache.get("tcins"):
            raise StopIteration          # đã có danh sách SP, khỏi tìm cửa hàng
        d = get_json(s, f"{RS}/nearby_stores_v1",
                     params={"key": TGT_KEY, "place": area.zip, "within": area.radius, "limit": 20, "channel": "WEB"})
        store_id = str(dig(d, "data", "nearby_stores", "stores", 0, "store_id", default=""))
    except (Blocked, StopIteration) as e:
        if isinstance(e, Blocked):
            raise
    except Exception as e:  # không có store id vẫn tìm được
        log.warning("target nearby_stores lỗi: %s", e)

    titles: dict[str, str] = {str(t): "" for t in cfg.get("tcins", [])}
    if fresh and cache.get("tcins"):
        titles.update(cache["tcins"])
    searched = 0
    for q in ([] if fresh and cache.get("tcins") else cfg.get("search_terms", [])):
        d = get_json(s, f"{RS}/plp_search_v2", params={
            "key": TGT_KEY, "channel": "WEB", "count": 24, "offset": 0, "keyword": q,
            "default_purchasability_filter": "false", "include_sponsored": "false",
            "page": "/s/" + q, "platform": "desktop", "pricing_store_id": store_id or "1263",
            "visitor_id": vid, "zip": area.zip})
        products = dig(d, "data", "search", "products", default=[]) or []
        searched += len(products)
        for p in products:
            title = html.unescape(dig(p, "item", "product_description", "title", default="") or "")
            if p.get("tcin") and ctx.match.ok(title):
                titles[str(p["tcin"])] = title
        time.sleep(0.6)
    if not (fresh and cache.get("tcins")):
        if cfg.get("search_terms") and searched == 0 and not cfg.get("tcins"):
            raise RuntimeError("Tìm kiếm Target trả về 0 sản phẩm — API có thể đã đổi")
        cache["tcins"] = {k: v for k, v in titles.items() if v}
        cache["ts"] = now().isoformat()
    ctx.notes.append(f"Target: đang canh {len(titles)} sản phẩm khớp"
                     + (": " + "; ".join(list(filter(None, titles.values()))[:6]) if titles else ""))

    hits = []
    for tcin, title in list(titles.items())[: int(cfg.get("max_items", 40))]:
        d = get_json(s, f"{RS}/fiats_v1", params={
            "key": TGT_KEY, "tcin": tcin, "nearby": area.zip, "radius": area.radius, "limit": 20,
            "include_only_available_stores": "true", "requested_quantity": 1})
        for loc in dig(d, "data", "fulfillment_fiats", "locations", default=[]) or []:
            qty = (loc.get("location_available_to_promise_quantity")
                   or loc.get("available_to_promise_quantity") or 0)
            try:
                qty = float(qty)
            except (TypeError, ValueError):
                qty = 0
            if qty <= 0:
                continue
            store = loc.get("store") or {}
            name = store.get("location_name") or loc.get("location_name") or "Target"
            city = dig(store, "mailing_address", "city", default="")
            if not area.ok(city):
                continue
            sid = store.get("location_id") or loc.get("location_id") or name
            hits.append(hit(f"target:{tcin}:{sid}", "target", title or f"Target TCIN {tcin}",
                            where=f"Target {name}" + (f" ({city})" if city and city.lower() not in name.lower() else ""),
                            status=f"Có hàng tại cửa hàng · ~{int(qty)} món",
                            url=f"https://www.target.com/p/-/A-{tcin}", kind="instore"))
        time.sleep(0.5)
    return hits


# ---------------------------------------------------------------- Best Buy (API chính thức)
def src_bestbuy(cfg, ctx: Ctx):
    key = os.environ.get("BESTBUY_API_KEY", "").strip()
    if not key:
        raise SkipSource("chưa có secret BESTBUY_API_KEY")
    s, area = ctx.s, ctx.area
    prods = {}
    for page in range(1, 6):
        d = get_json(s, "https://api.bestbuy.com/v1/products(search=pokemon)", params={
            "apiKey": key, "format": "json", "pageSize": 100, "page": page,
            "show": "sku,name,salePrice,onlineAvailability,inStoreAvailability,url"})
        for p in d.get("products", []):
            if ctx.match.ok(p.get("name")):
                prods[p["sku"]] = p
        if page >= int(d.get("totalPages") or 1):
            break
        time.sleep(0.3)

    hits = []
    for sku, p in list(prods.items())[: int(cfg.get("max_items", 40))]:
        price = p.get("salePrice")
        if cfg.get("alert_online", True) and p.get("onlineAvailability"):
            hits.append(hit(f"bestbuy:{sku}:online", "bestbuy", p["name"], where="BestBuy.com",
                            status="Có hàng online", url=p.get("url", ""), price=price, kind="online"))
        if not p.get("inStoreAvailability"):
            continue
        d = get_json(s, f"https://api.bestbuy.com/v1/products/{sku}/stores.json",
                     params={"postalCode": area.zip, "apiKey": key})
        for st in d.get("stores", []):
            try:
                if float(st.get("distance") or 0) > area.radius:
                    continue
            except ValueError:
                pass
            if not area.ok(st.get("city")):
                continue
            hits.append(hit(f"bestbuy:{sku}:{st.get('storeID')}", "bestbuy", p["name"],
                            where=f"Best Buy {st.get('name', '')} ({st.get('city', '')})",
                            status="Có hàng tại cửa hàng", url=p.get("url", ""), price=price, kind="instore"))
        time.sleep(0.3)
    return hits


# ---------------------------------------------------------------- Trang sản phẩm bất kỳ
IN_STOCK = ("instock", "limitedavailability", "preorder", "presale", "instoreonly")


def page_availability(text: str) -> bool | None:
    vals = []
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', text, re.S | re.I):
        try:
            data = json.loads(m.group(1).strip())
        except Exception:
            continue
        stack = [data]
        while stack:
            o = stack.pop()
            if isinstance(o, dict):
                for k, v in o.items():
                    if k == "availability" and isinstance(v, str):
                        vals.append(v.rsplit("/", 1)[-1].lower())
                    else:
                        stack.append(v)
            elif isinstance(o, list):
                stack.extend(o)
    m = re.search(r'"availabilityStatus"\s*:\s*"([A-Z_]+)"', text)   # Walmart
    if m:
        vals.append(m.group(1).replace("_", "").lower())
    if not vals:
        return None
    return any(v in IN_STOCK for v in vals)


def src_pages(cfg, ctx: Ctx):
    items = cfg.get("items") or []
    if not items:
        raise SkipSource("chưa có link sản phẩm nào trong config")
    hits, blocked, unknown = [], [], []
    for it in items:
        try:
            r = get(ctx.s, it["url"], headers={"Accept": "text/html"})
        except Blocked:
            blocked.append(it.get("name", it["url"]))
            continue
        ok = page_availability(r.text)
        if ok is None:
            unknown.append(it.get("name", it["url"]))
        elif ok:
            retailer = (it.get("retailer") or "page").lower()
            hits.append(hit(f"page:{it['url']}", retailer, it.get("name", "Sản phẩm"),
                            where=retailer.capitalize() + " online", status="Có hàng / mở bán",
                            url=it["url"], kind="online"))
        time.sleep(1.5)
    if blocked and len(blocked) == len(items):
        raise Blocked("mọi trang đều chặn: " + ", ".join(blocked))
    if unknown:
        log.warning("Không đọc được tình trạng hàng: %s", unknown)
    return hits


# ---------------------------------------------------------------- Feed tin tức / drawing
def parse_feed(xml_text: str):
    root = ET.fromstring(xml_text.encode() if isinstance(xml_text, str) else xml_text)
    out = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        f = {}
        for c in el:
            ct = c.tag.split("}")[-1]
            if ct == "link":
                f["link"] = c.get("href") or (c.text or "").strip()
            elif ct in ("title", "guid", "id", "description", "summary", "content", "pubDate", "updated", "published"):
                f.setdefault(ct, (c.text or "").strip())
        title = html.unescape(f.get("title", ""))
        body = re.sub(r"<[^>]+>", " ", html.unescape(f.get("description") or f.get("summary") or f.get("content") or ""))
        out.append({"id": f.get("guid") or f.get("id") or f.get("link") or title,
                    "title": title, "link": f.get("link", ""), "body": re.sub(r"\s+", " ", body).strip()})
    return out


def make_feed_source(feed: dict, keywords: list[str]):
    kws = [norm(k) for k in keywords]

    def src(_cfg, ctx: Ctx):
        r = get(ctx.s, feed["url"], headers={"Accept": "application/rss+xml, application/atom+xml, text/xml"})
        hits = []
        for it in parse_feed(r.text):
            text = norm(it["title"] + " " + it["body"])
            if not feed.get("all_items"):
                if "pokemon" not in text or not any(has_word(text, k) for k in kws):
                    continue
            hits.append(hit(f"feed:{it['id']}", "feed", it["title"] or "(không tiêu đề)",
                            where=feed["name"], status="Tin mới", url=it["link"], kind="news",
                            detail=it["body"][:280]))
        return hits
    return src


# ---------------------------------------------------------------- Discord
def embed(h: dict) -> dict:
    e = {"title": h["title"][:250], "color": COLORS.get(h["retailer"], COLORS["page"]),
         "fields": [], "timestamp": now().isoformat()}
    if h.get("url"):
        e["url"] = h["url"]
    if h["kind"] == "news":
        e["description"] = h.get("detail", "")[:400]
        e["footer"] = {"text": h["where"]}
        return e
    e["fields"].append({"name": "Ở đâu", "value": h["where"] or "?", "inline": True})
    e["fields"].append({"name": "Tình trạng", "value": h["status"], "inline": True})
    if h.get("price"):
        e["fields"].append({"name": "Giá", "value": f"${h['price']}", "inline": True})
    e["footer"] = {"text": "PokéWatch · " + h["retailer"].upper()}
    return e


def discord_send(content: str, embeds: list[dict]):
    url = os.environ.get("DISCORD_WEBHOOK", "").strip()
    if not url:
        log.warning("Chưa có DISCORD_WEBHOOK — chỉ in ra log:\n%s\n%s", content, json.dumps(embeds, ensure_ascii=False, indent=1))
        return
    chunks = [embeds[i:i + 10] for i in range(0, len(embeds), 10)] or [[]]
    for i, chunk in enumerate(chunks):
        payload = {"username": "PokéWatch", "content": content if i == 0 else "", "embeds": chunk,
                   "allowed_mentions": {"parse": ["everyone"]}}
        for _ in range(3):
            r = requests.post(url, json=payload, timeout=20)
            if r.status_code == 429:
                time.sleep(float(r.json().get("retry_after", 2)) + 0.5)
                continue
            r.raise_for_status()
            break
        time.sleep(1)


# ---------------------------------------------------------------- state
def load_env():
    f = ROOT / ".env"          # dùng trên tablet: DISCORD_WEBHOOK=...
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def load_state() -> dict:
    try:
        st = json.loads(STATE_PATH.read_text())
    except Exception:
        st = {}
    st.setdefault("available", {})
    st.setdefault("feeds_seen", {})
    st.setdefault("health", {})
    return st


def save_state(st: dict):
    cutoff = (now() - timedelta(days=45)).isoformat()
    st["feeds_seen"] = {k: v for k, v in st["feeds_seen"].items() if v >= cutoff}
    st["heartbeat"] = now().strftime("%Y-%m")     # giữ repo có hoạt động mỗi tháng
    STATE_PATH.write_text(json.dumps(st, indent=1, sort_keys=True, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- main
def build_sources(cfg: dict, only: str | None = None):
    srcs = cfg.get("sources", {})
    out = []
    for name, fn in (("target", src_target), ("bestbuy", src_bestbuy), ("pages", src_pages)):
        if (only == name) or (not only and srcs.get(name, {}).get("enabled", False)):
            out.append((name, fn, srcs.get(name, {})))
    if only:
        return out
    fc = srcs.get("feeds", {})
    if fc.get("enabled", False):
        for f in fc.get("urls", []):
            if not f.get("enabled", True):
                continue
            out.append((f"feed:{f['name']}", make_feed_source(f, fc.get("alert_keywords", [])), f))
    return out


def run(test: bool = False, only: str | None = None, state_path: str | None = None) -> int:
    global STATE_PATH
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    load_env()
    if state_path:
        STATE_PATH = ROOT / state_path
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    st = load_state()
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    ctx = Ctx(s, Matcher(cfg["products"]), Area(cfg["area"]), st)
    warn_after = int(cfg.get("health", {}).get("warn_after_failures", 8))
    ts = now().isoformat()

    alerts, system, report = [], [], []
    for name, fn, scfg in build_sources(cfg, only):
        h = st["health"].setdefault(name, {"fails": 0, "warned": False})
        try:
            hits = fn(scfg, ctx)
        except SkipSource as e:
            report.append(f"⏭️ **{name}** — bỏ qua: {e}")
            continue
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"[:300]
            log.warning("%s lỗi: %s", name, msg)
            report.append(f"❌ **{name}** — {msg}")
            h["fails"] += 1
            h["last_error"] = msg
            if h["fails"] >= warn_after and not h["warned"]:
                h["warned"] = True
                system.append(f"⚠️ Nguồn **{name}** lỗi {h['fails']} lần liên tiếp (có thể bị chặn hoặc web đổi): `{msg}`. "
                              f"Bot vẫn chạy các nguồn khác. Tắt nguồn này trong config.yaml nếu muốn.")
            continue

        if h.get("warned"):
            system.append(f"✅ Nguồn **{name}** chạy lại bình thường.")
        h.update(fails=0, warned=False)
        h.pop("last_error", None)
        report.append(f"✅ **{name}** — tìm thấy {len(hits)} mục khớp")

        if name.startswith("feed:"):
            first_time = not h.get("seeded")
            for x in hits:
                k = f"{name}|{x['key']}"
                if k not in st["feeds_seen"]:
                    st["feeds_seen"][k] = ts
                    if not first_time:            # lần đầu chỉ ghi nhận, không báo bài cũ
                        alerts.append(x)
            h["seeded"] = True
        else:
            prev = st["available"].get(name, {})
            cur = {}
            for x in hits:
                cur[x["key"]] = prev.get(x["key"], ts)
                if x["key"] not in prev:
                    alerts.append(x)
            st["available"][name] = cur

    if test:
        where = f" ({only}, chạy trên tablet)" if only else ""
        discord_send(f"🧪 **PokéWatch chạy thử{where}** — trạng thái từng nguồn:\n" + "\n".join(report + ctx.notes)
                     + (f"\n\nĐang có {len(alerts)} mục khớp (lần chạy thật sẽ báo những mục mới)." if alerts else ""), [])
        print("\n".join(report))
        return 0

    for m in system:
        discord_send(m, [])

    if alerts:
        cap = int(cfg.get("discord", {}).get("max_alerts_per_run", 25))
        instore = [a for a in alerts if a["kind"] == "instore"]
        others = [a for a in alerts if a["kind"] != "instore"]
        ping = "@everyone " if cfg.get("discord", {}).get("ping_everyone_for_instore", True) else ""
        groups = [
            (f"{ping}🟢 **Có hàng tại cửa hàng!**", [a for a in alerts if a["kind"] == "instore"]),
            ("🛒 **Có hàng online**", [a for a in alerts if a["kind"] == "online"]),
            ("📰 **Tin drop / drawing mới**", [a for a in alerts if a["kind"] == "news"]),
        ]
        dropped = 0
        for title, items in groups:
            if items:
                discord_send(title, [embed(a) for a in items[:cap]])
                dropped += max(0, len(items) - cap)
        if dropped:
            discord_send(f"…và {dropped} mục khác.", [])

    # Lần đầu chạy & mỗi sáng: 1 tin ngắn cho biết bot vẫn sống
    local = now().astimezone(ZoneInfo("America/New_York"))
    today = local.strftime("%Y-%m-%d") + (f"|{only}" if only else "")
    if not st.get("started"):
        st["started"] = True
        discord_send(f"👋 **PokéWatch{(' ' + only) if only else ''} bắt đầu theo dõi.** Tin cũ đã được ghi nhận, "
                     "từ giờ chỉ báo khi có hàng/tin mới.\n" + "\n".join(report), [])
        st["daily"] = today
    elif st.get("daily") != today and local.hour >= int(cfg.get("discord", {}).get("daily_hour", 8)):
        st["daily"] = today
        discord_send(f"☀️ PokéWatch{(' ' + only) if only else ''} vẫn chạy bình thường:\n" + "\n".join(report), [])

    save_state(st)
    print("\n".join(report))
    print(f"Báo {len(alerts)} mục mới.")
    return 0


def arg(name):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None


if __name__ == "__main__":
    sys.exit(run(test="--test" in sys.argv, only=arg("--only"), state_path=arg("--state")))
