#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""매장 게시판(소식·이벤트·스타일) 글 → 정적 페이지 — 표준 라이브러리만 씀

원본: riahn-site-builder/_build/board/sync.py
매장 저장소에는 .github/board/sync.py 로 복사된다 (gen.py 가 복사). 매장 저장소 쪽을 직접 고치지 말 것.

  python3 .github/board/sync.py                 Supabase 에서 공개 글을 받아 페이지 생성 (GitHub Actions)
  python3 .github/board/sync.py --offline       저장해 둔 posts.json 으로만 다시 생성 (gen.py 가 부름)
  python3 .github/board/sync.py --fixture F     시험용 글(F)로 생성 — posts.json 은 건드리지 않음

만드는 것
  /news/ /events/ /styles/ 목록, /<종류>/<글주소>/ 글 페이지, 홈 「매장 소식 · 이벤트」 칸,
  디자이너 소개(ko) 카드의 자기 스타일 글,
  sitemap.xml 게시판 주소, images/board/ 사진 (Supabase 저장소에서 내려받아 저장소에 둠)
"""
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(BASE))
KST = dt.timezone(dt.timedelta(hours=9))
DIRS = {"news": "news", "event": "events", "style": "styles"}          # DB 종류 → 주소
KINDS = ["news", "event", "style"]
D_MARK = re.compile(r"(<!--BOARD:d:([A-Za-z0-9_-]+)-->).*?(<!--/BOARD:d-->)", re.S)   # 디자이너 카드 안 자기 글 자리
D_MAX = 3                                                               # 카드에 보이는 글 수
HOME_B, HOME_E = "<!--BOARD:home-->", "<!--/BOARD:home-->"
SM_B, SM_E = "<!--BOARD-->", "<!--/BOARD-->"
IMG_DIR = "images/board"
NAME_OK = re.compile(r"^[A-Za-z0-9_-]{4,80}\.jpg$")


def A(s):
    return html.escape(str(s), quote=True)


def load_cfg():
    cfg = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))
    tpl = open(os.path.join(BASE, "template.html"), encoding="utf-8").read()
    return cfg, tpl


# ───────── 글 받기 ─────────
def fetch(cfg):
    url, key = cfg["supabase_url"].rstrip("/"), cfg["anon_key"]
    if not url or not key:
        sys.exit("config.json 에 supabase_url · anon_key 가 없습니다")
    q = urllib.parse.urlencode({"select": "*", "store": "eq." + cfg["store"], "hidden": "eq.false",
                                "order": "created_at.desc", "limit": "500"})
    req = urllib.request.Request(f"{url}/rest/v1/posts?{q}", headers={"apikey": key,   # 공개(publishable) 키는 apikey 머리말에만
                                                                     "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def download_images(cfg, posts):
    os.makedirs(os.path.join(ROOT, IMG_DIR), exist_ok=True)
    for p in posts:
        for im in p.get("images") or []:
            name = os.path.basename(im["path"])
            dst = os.path.join(ROOT, IMG_DIR, name)
            if not NAME_OK.match(name) or os.path.exists(dst):
                continue
            src = f'{cfg["supabase_url"].rstrip("/")}/storage/v1/object/public/board/{urllib.parse.quote(im["path"])}'
            with urllib.request.urlopen(src, timeout=60) as r:
                data = r.read()
            if data[:3] != b"\xff\xd8\xff":                                  # JPEG 만 받음
                raise ValueError(f"JPEG 아님: {im['path']}")
            open(dst, "wb").write(data)


# ───────── 글 정리 ─────────
def today():
    return dt.datetime.now(KST).date()


def _d(s):
    return dt.date.fromisoformat(s[:10]) if s else None


def _dt(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(KST)


def normalize(raw, cfg):
    posts = []
    for r in raw:
        if r.get("hidden") or r.get("kind") not in DIRS or r.get("store") != cfg["store"]:
            continue
        c = _dt(r["created_at"]); u = _dt(r.get("updated_at") or r["created_at"])
        imgs = [dict(im, file=os.path.basename(im["path"])) for im in (r.get("images") or [])
                if NAME_OK.match(os.path.basename(im.get("path", "")))]
        posts.append({
            "id": r["id"], "kind": r["kind"], "title": (r.get("title") or "").strip(), "body": (r.get("body") or "").strip(),
            "images": imgs, "designer": r.get("designer") or "", "category": r.get("category") or "",
            "start": _d(r.get("start_date")), "end": _d(r.get("end_date")), "created": c, "updated": max(u, c),
            "slug": c.strftime("%Y%m%d") + "-" + re.sub(r"[^0-9a-f]", "", r["id"].lower())[:6],
        })
    posts.sort(key=lambda p: p["created"], reverse=True)
    return posts


def ev_state(p, t=None):
    t = t or today()
    if p["start"] and p["start"] > t: return "soon", "예정"
    if p["end"] and p["end"] < t: return "end", "종료"
    return "on", "진행 중"


def ymd(d):
    return f"{d.year}.{d.month:02d}.{d.day:02d}"


def period(p):
    if not (p["start"] or p["end"]): return ""
    return f'{ymd(p["start"]) if p["start"] else ""} ~ {ymd(p["end"]) if p["end"] else ""}'.strip()


def flat(s):
    return re.sub(r"\s+", " ", s).strip()


def cut(s, n):
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


_URL = re.compile(r"https?://[^\s<>\"']+")


def body_html(text):
    out = []
    for para in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        if not para.strip():
            continue
        esc = A(para.strip())
        esc = _URL.sub(lambda m: f'<a href="{m.group(0)}" target="_blank" rel="noopener nofollow">{m.group(0)}</a>', esc)
        out.append("<p>" + esc.replace("\n", "<br>") + "</p>")
    return "\n".join(out)


# ───────── 페이지 조각 ─────────
def dmap(cfg):
    return {d["key"]: d for d in cfg["designers"]}


def dlabel(cfg, key):
    d = dmap(cfg).get(key)
    return f'{d["name"]} {d["rank"]}' if d else ""


def img(cfg, im, alt, eager=False, cls=""):
    load = 'loading="eager" fetchpriority="high"' if eager else 'loading="lazy"'
    c = f' class="{cls}"' if cls else ""
    return f'<img{c} src="/{IMG_DIR}/{im["file"]}" alt="{A(alt)}" width="{im["w"]}" height="{im["h"]}" {load}>'


def alt_of(cfg, p, i=None):
    k = cfg["kinds"][p["kind"]]["label"]
    who = dlabel(cfg, p["designer"]) if p["kind"] == "style" else ""
    extra = " ".join(x for x in (who, p["category"]) if x)
    return f'{cfg["area"]} {k} - {p["title"]}' + (f" ({extra})" if extra else "") + (f" 사진 {i}" if i else "")


def meta_line(cfg, p):
    bits = []
    if p["kind"] == "event":
        cls, lbl = ev_state(p)
        bits.append(f'<span class="badge {cls}">{lbl}</span>')
        if period(p): bits.append(f"<span>{period(p)}</span>")
    else:
        bits.append(f'<time datetime="{p["created"].date().isoformat()}">{ymd(p["created"].date())}</time>')
    if p["kind"] == "style" and p["designer"]:
        bits.append(f"<span>{A(dlabel(cfg, p['designer']))}</span>")
    if p["category"]:
        bits.append(f"<span>{A(p['category'])}</span>")
    return '<div class="board-meta">' + "".join(bits) + "</div>"


def href(p):
    return f'/{DIRS[p["kind"]]}/{p["slug"]}/'


def card(cfg, p, h="h3"):
    im = img(cfg, p["images"][0], alt_of(cfg, p)) if p["images"] else ""
    ex = cut(flat(p["body"]), 70)
    return (f'      <a class="board-card{"" if im else " no-img"}" href="{href(p)}">\n'
            + (f"        {im}\n" if im else "")
            + f'        <div class="board-card-body">\n          {meta_line(cfg, p)}\n          <{h}>{A(p["title"])}</{h}>\n'
            + (f"          <p>{A(ex)}</p>\n" if ex else "") + "        </div>\n      </a>")


def tabs(cfg, kind):
    a = []
    for k in KINDS:
        on = ' class="on" aria-current="page"' if k == kind else ""
        a.append(f'<a href="/{DIRS[k]}/"{on}>{cfg["kinds"][k]["h1"]}</a>')
    return f'<nav class="board-tabs" aria-label="게시판">{"".join(a)}</nav>'


def crumbs_html(items):
    parts = []
    for i, (name, link) in enumerate(items):
        if i: parts.append('<span class="sep">/</span>')
        parts.append(f'<a href="{link}">{A(name)}</a>' if i < len(items) - 1 else f"<span>{A(name)}</span>")
    return '<nav class="breadcrumb" aria-label="현재 위치">' + "".join(parts) + "</nav>"


def cta(cfg):
    return (f'<div class="service-cta">\n  <p>{A(cfg["cta"])}</p>\n'
            f'  <a class="btn btn-wood" href="{A(cfg["book_url"])}" target="_blank" rel="noopener">네이버 예약</a>\n</div>')


# ───────── JSON-LD ─────────
def jld(o):
    return '<script type="application/ld+json">\n' + json.dumps(o, ensure_ascii=False, indent=2) + "\n</script>"


def primary(cfg, p_list):
    for p in p_list:
        for im in p["images"]:
            if im["w"] >= 1200:
                return f"board/{im['file']}", im["w"], im["h"]              # images/ 아래 경로
    return tuple(cfg["default_image"])


def webpage(cfg, path, title, pim):
    u = cfg["domain"] + "/" + path
    return {"@context": "https://schema.org", "@type": "WebPage", "@id": u + "#webpage", "url": u, "name": title, "inLanguage": "ko",
            "primaryImageOfPage": {"@type": "ImageObject", "url": f'{cfg["domain"]}/images/{pim[0]}',
                                   "contentUrl": f'{cfg["domain"]}/images/{pim[0]}', "width": pim[1], "height": pim[2]}}


def bc(cfg, items):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": cfg["domain"] + l} for i, (n, l) in enumerate(items)]}


# ───────── 페이지 ─────────
def page(tpl, path, title, desc, pim, blocks, body, active):
    s = tpl
    for k, v in (("__TITLE__", A(title)), ("__DESC__", A(desc)), ("__PATH__", path), ("__IMG__", pim[0]),
                 ("__JSONLD__", "\n".join(jld(b) for b in blocks)), ("__BODY__", body)):
        s = s.replace(k, v)
    return s.replace(f'href="/{active}/">', f'href="/{active}/" class="active">', 2) if active else s


def list_page(cfg, tpl, kind, posts):
    K = cfg["kinds"][kind]; d = DIRS[kind]; mine = [p for p in posts if p["kind"] == kind]
    if kind == "event":                                                 # 진행 중·예정 먼저, 종료는 뒤로
        mine.sort(key=lambda p: (ev_state(p)[0] == "end", -(p["created"].timestamp())))
    items = [("홈", "/"), (K["h1"], f"/{d}/")]
    head = (f'\n<div class="page-head">\n  <div class="eyebrow">{K["eyebrow"]}</div>\n  <h1>{K["h1"]}</h1>\n  <p>{A(K["lead"])}</p>\n'
            f"  {crumbs_html(items)}\n</div>\n")
    if not mine:
        inner = f'    <p class="board-empty">{A(K["empty"])}</p>'
    elif kind == "style":
        by = {}
        for p in mine: by.setdefault(p["designer"], []).append(p)
        order = [x["key"] for x in cfg["designers"] if x["key"] in by] + [k for k in by if k not in dmap(cfg)]
        chips = "".join(f'<a href="#d-{k}">{A(dlabel(cfg, k) or "기타")} <small>{len(by[k])}</small></a>' for k in order)
        secs = []
        for k in order:
            tiles = []
            for p in by[k]:
                if p["images"]:
                    tiles.append(f'        <a href="{href(p)}">{img(cfg, p["images"][0], alt_of(cfg, p))}<span>{A(p["title"])}</span></a>')
                else:
                    tiles.append(f'        <a class="no-img" href="{href(p)}"><span>{A(p["title"])}</span></a>')
            link = f' <a class="more" href="/designers/#designer-{k}">디자이너 소개</a>' if k in dmap(cfg) else ""
            secs.append(f'    <section class="style-sec" id="d-{k}">\n      <h2>{A(dlabel(cfg, k) or "기타")}{link}</h2>\n'
                        f'      <div class="style-grid">\n' + "\n".join(tiles) + "\n      </div>\n    </section>")
        inner = f'    <nav class="style-chips" aria-label="디자이너별 보기">{chips}</nav>\n' + "\n".join(secs)
    else:
        inner = '    <div class="board-list">\n' + "\n".join(card(cfg, p, "h2") for p in mine) + "\n    </div>"
    body = head + f'\n<section class="pt-s">\n  <div class="wrap">\n    {tabs(cfg, kind)}\n{inner}\n  </div>\n</section>\n' + cta(cfg) + "\n"
    pim = primary(cfg, mine)
    blocks = [webpage(cfg, f"{d}/", K["title"], pim), bc(cfg, items)]
    return page(tpl, f"{d}/", K["title"], K["desc"], pim, blocks, body, "news")


def post_page(cfg, tpl, p, posts, title, desc):
    K = cfg["kinds"][p["kind"]]; d = DIRS[p["kind"]]; path = f"{d}/{p['slug']}/"
    items = [("홈", "/"), (K["h1"], f"/{d}/"), (p["title"], "/" + path)]
    photos = "\n".join("    " + img(cfg, im, alt_of(cfg, p, i + 1 if len(p["images"]) > 1 else None), eager=(i == 0))
                       for i, im in enumerate(p["images"]))
    who = ""
    if p["kind"] == "style" and p["designer"] in dmap(cfg):
        dd = dmap(cfg)[p["designer"]]
        who = (f'  <p class="board-who"><a href="/designers/#designer-{dd["key"]}">{A(dd["name"])} {A(dd["rank"])} 소개 보기</a>'
               f' · <a href="/styles/#d-{dd["key"]}">이 디자이너 스타일 더 보기</a></p>\n')
    more = [x for x in posts if x["kind"] == p["kind"] and x["id"] != p["id"]][:3]
    more_html = ""
    if more:
        more_html = (f'\n<section class="tint">\n  <div class="wrap">\n    <div class="sec-head"><h2>다른 {K["label"]}</h2></div>\n'
                     f'    <div class="board-list">\n' + "\n".join(card(cfg, x) for x in more) + "\n    </div>\n  </div>\n</section>\n")
    body = (f'\n<article class="board-post">\n  {crumbs_html(items)}\n  {meta_line(cfg, p)}\n  <h1>{A(p["title"])}</h1>\n'
            + (f'  <div class="board-photos">\n{photos}\n  </div>\n' if photos else "")
            + f'  <div class="board-text">\n{body_html(p["body"])}\n  </div>\n' + who
            + f'  <p class="board-back"><a class="btn btn-outline" href="/{d}/">{K["h1"]} 목록</a></p>\n</article>\n'
            + more_html + cta(cfg) + "\n")
    pim = primary(cfg, [p])
    art = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": cut(p["title"], 110),
           "datePublished": p["created"].isoformat(timespec="seconds"), "dateModified": p["updated"].isoformat(timespec="seconds"),
           "inLanguage": "ko", "mainEntityOfPage": cfg["domain"] + "/" + path,
           "image": [f'{cfg["domain"]}/{IMG_DIR}/{im["file"]}' for im in p["images"]] or [f'{cfg["domain"]}/images/{pim[0]}'],
           "author": {"@type": "Organization", "name": cfg["name"], "url": cfg["domain"] + "/"},
           "publisher": {"@type": "Organization", "name": cfg["name"], "logo": {"@type": "ImageObject", "url": cfg["domain"] + "/images/logo.png"}}}
    if p["kind"] == "style" and p["designer"] in dmap(cfg):
        art["author"] = {"@type": "Person", "name": dmap(cfg)[p["designer"]]["name"], "url": f'{cfg["domain"]}/designers/#designer-{p["designer"]}'}
    blocks = [art, webpage(cfg, path, title, pim), bc(cfg, items)]
    return path, page(tpl, path, title, desc, pim, blocks, body, "news")


def titles_descs(cfg, posts):
    """글마다 다른 title(60자 이내)·description(80~120자)"""
    name, seen_t, seen_d, out = cfg["name"], set(), set(), {}
    for p in sorted(posts, key=lambda p: p["created"]):
        lbl = cfg["kinds"][p["kind"]]["label"]
        tail = f" · {lbl} | {name}"
        t = cut(p["title"], 60 - len(tail)) + tail
        if t in seen_t:
            stamp = f' ({p["created"].month}.{p["created"].day})'
            t = cut(p["title"], 60 - len(tail) - len(stamp)) + stamp + tail
            n = 2
            while t in seen_t:      # 같은 날 같은 제목이 셋 이상 (2026-12-22)
                st2 = f"{stamp[:-1]}-{n})"; t = cut(p["title"], 60 - len(tail) - len(st2)) + st2 + tail; n += 1
        seen_t.add(t)
        lead = f"{name} {lbl}"
        if p["kind"] == "style" and p["designer"]: lead += f" · {dlabel(cfg, p['designer'])}"
        if p["kind"] == "event" and period(p): lead += f" ({period(p)})"
        d = f"{lead} — {p['title']}. {flat(p['body'])}"
        for extra in (cfg["desc_tail"], cfg["kinds"][p["kind"]]["lead"]):    # 짧은 글은 80자가 될 때까지 매장 안내를 붙임
            if len(d) >= 80: break
            d = d.rstrip(". ") + ". " + extra
        d = cut(d, 120)
        if d in seen_d:
            base, n = d, 2
            d = cut(f"{ymd(p['created'].date())} {base}", 120)
            while d in seen_d:
                d = cut(f"{ymd(p['created'].date())} ({n}) {base}", 120); n += 1
        seen_d.add(d)
        out[p["id"]] = (t, d)
    return out


def home_block(cfg, posts):
    t = today()
    evs = sorted([p for p in posts if p["kind"] == "event" and ev_state(p, t)[0] != "end"],
                 key=lambda p: (p["end"] or dt.date.max))
    news = [p for p in posts if p["kind"] == "news"]
    pick = (evs + news)[:3]
    if not pick:
        return ""
    H = cfg["home"]
    btns = [f'<a class="btn btn-outline" href="/news/">{H["news_btn"]}</a>']
    if evs: btns.append(f'<a class="btn btn-outline" href="/events/">{H["event_btn"]}</a>')
    return (f'\n<section class="board-home">\n  <div class="wrap">\n    <div class="sec-head">\n      <div class="eyebrow">{H["eyebrow"]}</div>\n'
            f'      <h2>{H["h2"]}</h2>\n    </div>\n    <div class="board-list">\n' + "\n".join(card(cfg, p) for p in pick)
            + f'\n    </div>\n    <p class="center-cta board-btns">{"".join(btns)}</p>\n  </div>\n</section>\n')


def designer_block(cfg, posts, key):
    """디자이너 소개 카드 안: 그 디자이너가 올린 스타일 글 최신 3개 (없으면 빈칸)"""
    mine = [p for p in posts if p["kind"] == "style" and p["designer"] == key]
    if not mine:
        return ""
    name = dmap(cfg)[key]["name"] if key in dmap(cfg) else ""
    li = []
    for p in mine[:D_MAX]:
        im = img(cfg, p["images"][0], alt_of(cfg, p)) if p["images"] else ""
        day = p["created"].date()
        m = f'<time datetime="{day.isoformat()}">{ymd(day)}</time>' + (f' · {A(p["category"])}' if p["category"] else "")
        li.append(f'              <li><a href="{href(p)}">{im}<span><span class="t">{A(p["title"])}</span><span class="m">{m}</span></span></a></li>')
    more = (f'<a href="/styles/#d-{key}" aria-label="{A(name)} 스타일 글 전체 보기">전체 보기</a>' if len(mine) > D_MAX else "")
    return (f'\n          <div class="d-posts">\n            <div class="d-posts-head"><span>{A(name)} 스타일 글 {len(mine)}</span>{more}</div>\n'
            f'            <ul>\n' + "\n".join(li) + "\n            </ul>\n          </div>\n")


# ───────── 쓰기 ─────────
def wr(rel, s):
    full = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    old = open(full, encoding="utf-8").read() if os.path.exists(full) else None
    if old != s:
        open(full, "w", encoding="utf-8", newline="\n").write(s)
    return old != s


def clean(posts):
    keep = {(DIRS[p["kind"]], p["slug"]) for p in posts}
    for d in DIRS.values():
        base = os.path.join(ROOT, d)
        if not os.path.isdir(base): continue
        for x in os.listdir(base):
            full = os.path.join(base, x)
            if os.path.isdir(full) and (d, x) not in keep:
                for f in os.listdir(full): os.remove(os.path.join(full, f))
                os.rmdir(full)
    used = {im["file"] for p in posts for im in p["images"]}
    base = os.path.join(ROOT, IMG_DIR)
    if os.path.isdir(base):
        for f in os.listdir(base):
            if f not in used: os.remove(os.path.join(base, f))


def render(cfg, tpl, posts):
    td = titles_descs(cfg, posts)
    sm = []
    for kind in KINDS:
        wr(f"{DIRS[kind]}/index.html", list_page(cfg, tpl, kind, posts))
        mine = [p for p in posts if p["kind"] == kind]
        last = max([p["updated"].date() for p in mine], default=None)
        sm.append((f"{DIRS[kind]}/", last, "0.6"))
    for p in posts:
        path, s = post_page(cfg, tpl, p, posts, *td[p["id"]])
        wr(path + "index.html", s)
        sm.append((path, p["updated"].date(), "0.5"))
    clean(posts)
    # 홈 칸
    hp = os.path.join(ROOT, "index.html")
    home_changed = False
    if os.path.exists(hp):
        s = open(hp, encoding="utf-8").read()
        if HOME_B in s:
            new = re.sub(re.escape(HOME_B) + ".*?" + re.escape(HOME_E), lambda m: HOME_B + home_block(cfg, posts) + HOME_E, s, flags=re.S)
            home_changed = wr("index.html", new)
    # 디자이너 소개 카드 (한국어) — 각자 자기 스타일 글만
    dp = os.path.join(ROOT, "designers", "index.html")
    designers_changed = False
    if os.path.exists(dp):
        s = open(dp, encoding="utf-8").read()
        if D_MARK.search(s):
            designers_changed = wr("designers/index.html",
                                   D_MARK.sub(lambda m: m.group(1) + designer_block(cfg, posts, m.group(2)) + m.group(3), s))
    # sitemap
    sp = os.path.join(ROOT, "sitemap.xml")
    s = open(sp, encoding="utf-8").read()
    s = re.sub(r"\n?" + re.escape(SM_B) + ".*?" + re.escape(SM_E), "", s, flags=re.S)
    t = today().isoformat()
    for changed, path in ((home_changed, "/"), (designers_changed, "/designers/")):   # 칸이 바뀐 페이지는 lastmod 도 오늘
        if changed:
            s = re.sub(r"(<loc>" + re.escape(cfg["domain"] + path) + r"</loc>\s*<lastmod>)[^<]*", r"\g<1>" + t, s, count=1)
    urls = "".join(f'\n  <url>\n    <loc>{cfg["domain"]}/{p}</loc>\n    <lastmod>{min(d.isoformat(), t) if d else t}</lastmod>\n'
                   f"    <priority>{pr}</priority>\n"
                   f'    <xhtml:link rel="alternate" hreflang="ko" href="{cfg["domain"]}/{p}"/>\n'
                   f'    <xhtml:link rel="alternate" hreflang="x-default" href="{cfg["domain"]}/{p}"/>\n  </url>' for p, d, pr in sm)
    s = s.replace("</urlset>", f"  {SM_B}{urls}\n  {SM_E}\n</urlset>")
    wr("sitemap.xml", s)
    return len(posts)


def main():
    cfg, tpl = load_cfg()
    cache = os.path.join(BASE, "posts.json")
    if "--fixture" in sys.argv:
        raw = json.load(open(sys.argv[sys.argv.index("--fixture") + 1], encoding="utf-8"))
    elif "--offline" in sys.argv:
        raw = json.load(open(cache, encoding="utf-8")) if os.path.exists(cache) else []
    else:
        raw = fetch(cfg)
        posts = normalize(raw, cfg)
        download_images(cfg, raw)
        keep = [r for r in raw if r["id"] in {p["id"] for p in posts}]
        wr(os.path.relpath(cache, ROOT), json.dumps(keep, ensure_ascii=False, indent=1) + "\n")
    n = render(cfg, tpl, normalize(raw, cfg))
    print(f"게시판 글 {n}개 반영")


if __name__ == "__main__":
    main()
