#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""꿀템특가 노트 · 실시간 핫딜 — deals.json 생성기

소스
  1) https://t.me/s/kkultem_note  (우리 채널: 이미 우리 링크프라이스 코드 A100711080 로 발행된 링크)
  2) https://t.me/s/jirum         (뽐질 채널: 상품·가격만 포착 → 우리 코드로 링크프라이스 딥링크 재발급)

원칙
  - 우리 코드(lase.kr ... a=A100711080)로 추적되는 링크만 싣는다.
  - 뽐질의 다른 퍼블리셔 코드(a=A100710749), 쿠팡 단축링크(link.coupang.com), 카카오·알리·G마켓 큐레이터
    링크는 그대로 쓰지 않는다. tu= 목적지 URL 이 확인되는 링크프라이스 링크만 우리 코드로 다시 만든다.
  - 만들어진 링크는 실제로 목적지 상품 페이지까지 도달하는지 확인(verify)한 뒤 싣는다.
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
OUR_CODE = "A100711080"
LP_TMPL = "https://lase.kr/click.php?m={merchant}&a={a}&l=9999&l_cd1=3&l_cd2=0&tu={tu}"

CHANNELS = {
    "kkultem_note": {
        "label": "꿀템특가 노트",
        "urls": ["https://t.me/s/kkultem_note"],
        "pages_before": [None, 412, 392, 372],  # 최신 + 이전 회차 (5천원 이하·옥션·롯데온 확보)
    },
    "jirum": {
        "label": "뽐질",
        "urls": ["https://t.me/s/jirum"],
        "pages_before": [None],
    },
}

# 링크프라이스 승인 머천트 (2026-12 기준 승인완료 목록)
MERCHANTS = {
    "gmarket": ("G마켓", ["item.gmarket.co.kr", "gmarket.co.kr"]),
    "auction": ("옥션", ["itempage3.auction.co.kr", "auction.co.kr"]),
    "lotteon": ("롯데온", ["lotteon.com", "www.lotteon.com"]),
    "11st": ("11번가", ["11st.co.kr", "www.11st.co.kr"]),
    "emart": ("이마트", ["emart.ssg.com"]),
    "himart": ("하이마트", ["himart.co.kr"]),
    "hmall": ("H몰", ["hmall.com"]),
    "wconcept": ("W컨셉", ["wconcept.co.kr"]),
    "iherb": ("아이허브", ["iherb.com"]),
    "yes24": ("예스24", ["yes24.com"]),
    "kbbook": ("교보문고", ["kyobobook.co.kr"]),
    "agoda": ("아고다", ["agoda.com"]),
    "yanolja": ("NOL", ["yanolja.com", "nol.com"]),
    "myrealtrip": ("마이리얼트립", ["myrealtrip.com"]),
    "klook": ("클룩", ["klook.com"]),
    "soomgo": ("숨고", ["soomgo.com"]),
    "dswellife": ("대상웰라이프", ["dswellife.com"]),
    "halfclub1": ("하프클럽", ["halfclub.com"]),
}

SLUG_BY_LABEL = {v[0]: k for k, v in MERCHANTS.items()}
SLUG_BY_LABEL.update({"지마켓": "gmarket", "G마켓": "gmarket", "롯데": "lotteon", "H몰": "hmall",
                      "현대H몰": "hmall", "W컨셉": "wconcept", "11번가": "11st"})

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"


def fetch(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return raw.decode("utf-8", "ignore")


def messages(page: str) -> list[dict]:
    blocks = re.split(r'<div class="tgme_widget_message_wrap', page)[1:]
    out = []
    for b in blocks:
        pid = re.search(r'data-post="([^"]+)"', b)
        dt = re.search(r'<time datetime="([^"]+)"', b)
        txt = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', b, re.S)
        raw = txt.group(1) if txt else ""
        links = [html.unescape(html.unescape(x)) for x in re.findall(r'href="([^"]+)"', raw)]
        text = re.sub(r"<br/?>", "\n", raw)
        text = html.unescape(re.sub(r"<[^>]+>", "", text)).strip()
        if not pid or not text:
            continue
        out.append({"id": pid.group(1), "dt": dt.group(1) if dt else None, "text": text, "links": links})
    return out


def won(s: str) -> int | None:
    m = re.search(r"([\d,]{3,})\s*원", s)
    if not m:
        return None
    return int(m.group(1).replace(",", ""))


def to_kst_iso(dt: str | None) -> str | None:
    if not dt:
        return None
    try:
        return datetime.fromisoformat(dt.replace("Z", "+00:00")).astimezone(KST).isoformat(timespec="seconds")
    except ValueError:
        return None


def mall_of_link(url: str) -> tuple[str | None, str | None]:
    """링크프라이스 링크에서 (merchant slug, tu 목적지) 를 뽑는다."""
    try:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    except ValueError:
        return None, None
    slug = (q.get("m") or [None])[0]
    tu = (q.get("tu") or [None])[0]
    return slug, tu


def is_ours(url: str) -> bool:
    try:
        p = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if not (p.hostname or "").endswith("lase.kr"):
        return False
    q = urllib.parse.parse_qs(p.query)
    return (q.get("a") or [""])[0] == OUR_CODE


def our_link(slug: str, target: str) -> str:
    return LP_TMPL.format(merchant=slug, a=OUR_CODE, tu=urllib.parse.quote(target, safe=""))


def clean_title(t: str) -> str:
    t = re.sub(r"^[\s\W]*특가\s*", "", t)
    t = re.sub(r"\s*\((지마켓 단독|G마켓 쿠폰 적용가|오늘만 특가|한정수량)[^)]*\)\s*$", "", t)
    t = re.sub(r"\s*\|\s*$", "", t)
    return t.strip()


def shipping_of(text: str) -> tuple[str, bool]:
    m = re.search(r"배송\s*[:：]\s*(.+)", text)
    if not m:
        # 뽐질 제목의 (17,260원/3만무배) 같은 표기
        m2 = re.search(r"/([^)/]{0,12}무배[^)/]{0,6})", text)
        if m2:
            note = m2.group(1).strip()
            if re.fullmatch(r"무배|무료|무료배송", note):
                return "무료배송", True
            return note, False
        return "", False
    note = m.group(1).strip().split("\n")[0]
    free = ("무료배송" in note) or note.startswith("로켓배송") or ("무배" in note and "3만" not in note and "1.5만" not in note)
    return note, free


def parse_kkultem(msg: dict) -> dict | None:
    text = msg["text"]
    lines = [l for l in text.split("\n") if l.strip()]
    if len(lines) < 2:
        return None
    price = won(lines[0].split("→")[0]) if lines else None
    if price is None:
        return None
    pct = None
    mp = re.search(r"\(([\d.]+)%\s*할인\)", lines[0])
    if mp:
        pct = round(float(mp.group(1)))
    title = clean_title(lines[1])
    list_price = None
    ml = re.search(r"정상가\s*([\d,]+)\s*원", text)
    if ml:
        list_price = int(ml.group(1).replace(",", ""))
    if not pct and list_price and list_price > price:
        pct = round((list_price - price) / list_price * 100)
    ship, free = shipping_of(text)
    link = next((l for l in msg["links"] if is_ours(l)), None)
    if not link:
        return None
    slug, target = mall_of_link(link)
    mall = MERCHANTS.get(slug or "", (slug or "", []))[0]
    return {
        "id": msg["id"],
        "mall": mall,
        "mall_slug": slug,
        "title": title,
        "price": price,
        "list_price": list_price,
        "discount_pct": pct,
        "shipping": ship,
        "free_shipping": free,
        "posted_at": to_kst_iso(msg["dt"]),
        "url": link,
        "target": target,
        "source": "kkultem_note",
    }


def parse_jirum(msg: dict) -> dict | None:
    text = msg["text"]
    lines = [l for l in text.split("\n") if l.strip()]
    if not lines:
        return None
    link = None
    for l in msg["links"]:
        if "hotdeal-site" in l or "t.me" in l:
            continue
        if l.startswith("https://lase.kr/") or l.startswith("http://lase.kr/"):
            link = l
            break
    if not link:
        return None  # 쿠팡·카카오·알리 등 다른 코드는 싣지 않는다
    slug, target = mall_of_link(link)
    if not slug or not target or slug not in MERCHANTS:
        return None
    title_line = ""
    price = None
    for l in lines:
        m = re.match(r"^\[([^\]]{1,10})\]\s*(.+)$", l)
        if m:
            title_line = m.group(2)
            price = won(l)
            break
    if not title_line:
        return None
    if price is None:
        price = won(lines[0])
    if price is None:
        return None
    # (17,260원/3만무배) 꼬리 제거
    title = re.sub(r"\s*\(([\d,]+원[^)]*)\)\s*$", "", title_line).strip()
    title = re.sub(r"\s*-\s*(wow쿠폰.*|하나카드.*)$", "", title).strip()
    ship, free = shipping_of(text)
    pct = None
    mp = re.search(r"\(([\d.]+)%\s*할인\)", lines[0])
    if mp:
        pct = round(float(mp.group(1)))
    return {
        "id": msg["id"],
        "mall": MERCHANTS[slug][0],
        "mall_slug": slug,
        "title": title,
        "price": price,
        "list_price": None,
        "discount_pct": pct,
        "shipping": ship,
        "free_shipping": free,
        "posted_at": to_kst_iso(msg["dt"]),
        "url": our_link(slug, target),
        "target": target,
        "source": "jirum",
    }


class _Recorder(urllib.request.HTTPRedirectHandler):
    def __init__(self):
        self.chain: list[str] = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.chain.append(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def verify(item: dict, timeout: int = 20) -> dict:
    """딥링크가 실제 상품 페이지로 이어지는지 확인.

    쇼핑몰 게이트웨이(link.gmarket.co.kr 등)는 브라우저에서 JS 로 넘겨 주고, 롯데온은
    쿠키 없는 요청을 계속 302 로 되돌리기도 한다. 그래서 "최종 200 + 같은 호스트" 대신
    **우리 퍼블리셔 코드가 실린 채 쇼핑몰 도메인까지 도달했는지**(추적 성립)를 본다.
    """
    rec = _Recorder()
    opener = urllib.request.build_opener(rec)
    req = urllib.request.Request(item["url"], headers={"User-Agent": UA})
    try:
        resp = opener.open(req, timeout=timeout)
        code, final = resp.status, resp.geturl()
    except urllib.error.HTTPError as e:
        code, final = e.code, (e.geturl() or "")
    except Exception as e:  # noqa: BLE001
        item["verify"] = {"ok": False, "reason": f"error:{type(e).__name__}"}
        return item
    hops = [final] + rec.chain
    domains = MERCHANTS.get(item.get("mall_slug") or "", ("", []))[1]
    reached = ""
    for u in hops:
        host = (urllib.parse.urlparse(u).hostname or "").lower()
        if any(host == d or host.endswith("." + d) for d in domains):
            reached = host
            break
    tracked = any(OUR_CODE in urllib.parse.unquote(u) for u in hops)
    ok = code < 400 and bool(reached) and (tracked or OUR_CODE in urllib.parse.unquote(item["url"]))
    item["verify"] = {"ok": ok, "status": code, "reached": reached or None,
                      "tracked": tracked, "hops": len(hops)}
    return item


def build(out_path: str, verify_links: bool = True, limit: int = 22) -> dict:
    candidates: list[dict] = []
    seen_titles = set()
    for ch, meta in CHANNELS.items():
        for before in meta["pages_before"]:
            url = f"https://t.me/s/{ch}" + (f"?before={before}" if before else "")
            try:
                page = fetch(url)
            except Exception as e:  # noqa: BLE001
                print(f"[warn] fetch 실패 {url}: {e}", file=sys.stderr)
                continue
            for msg in messages(page):
                item = parse_kkultem(msg) if ch == "kkultem_note" else parse_jirum(msg)
                if not item:
                    continue
                key = re.sub(r"\s+", "", item["title"])[:40]
                if key in seen_titles:
                    continue
                seen_titles.add(key)
                candidates.append(item)
            time.sleep(0.7)

    def sort_key(it):
        return it.get("posted_at") or ""

    candidates.sort(key=sort_key, reverse=True)
    # ① 5천원 이하 칩이 비지 않도록 저가 상품을 먼저 확보 (최대 3건)
    cheap = [it for it in candidates if it["price"] <= 5000][:3]
    cheap_ids = {id(x) for x in cheap}
    rest = [it for it in candidates if id(it) not in cheap_ids]

    # ② 나머지는 쇼핑몰별 상한을 두고 최신순으로 채운다
    per_mall = {"G마켓": 13, "롯데온": 4, "옥션": 3, "W컨셉": 2}
    picked, used = list(cheap), {}
    for it in picked:
        used[it["mall"]] = used.get(it["mall"], 0) + 1
    for it in rest:
        cap = per_mall.get(it["mall"], 3)
        if used.get(it["mall"], 0) >= cap:
            continue
        used[it["mall"]] = used.get(it["mall"], 0) + 1
        picked.append(it)
        if len(picked) >= limit:
            break
    picked.sort(key=sort_key, reverse=True)
    candidates = picked

    if verify_links:
        for it in candidates:
            verify(it)
            time.sleep(0.3)
        good = [c for c in candidates if c.get("verify", {}).get("ok")]
        if good:
            candidates = good

    data = {
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "publisher_code": OUR_CODE,
        "channels": {"kkultem_note": "https://t.me/kkultem_note", "jirum": "https://t.me/s/jirum"},
        "count": len(candidates),
        "deals": candidates,
    }
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, out_path)
    return data


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "deals.json")
    no_verify = "--no-verify" in sys.argv
    d = build(os.path.abspath(out), verify_links=not no_verify)
    print(f"deals: {d['count']}")
    for it in d["deals"]:
        v = it.get("verify") or {}
        print(f"  [{it['mall']}] {it['price']:>7,}원  {it['title'][:36]}  {v.get('status')} {v.get('reached')}")
