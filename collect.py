#!/usr/bin/python3
"""Collect fresh AI/engineering items from public sources into out/candidates.json."""
import html, json, re, sys, time, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UA = "briefing-reader/1.0"
NOW = datetime.now(timezone.utc)

ARXIV = "https://export.arxiv.org/api/query?search_query=cat:{}&sortBy=submittedDate&sortOrder=descending&max_results=25"
SOURCES = [(f"arXiv {c}", cat, "paper", ARXIV.format(c)) for c, cat in [
    ("cs.AI", "KI"), ("cs.LG", "KI"), ("cs.CL", "KI"), ("cs.RO", "Robotik"),
    ("cs.AR", "Chips"), ("eess.SY", "Elektrotechnik")]]
SOURCES += [
    ("Hugging Face Papers", "KI", "hf", "https://huggingface.co/api/daily_papers?limit=30"),
    ("GitHub", "Software", "github", "https://api.github.com/search/repositories?q=created:>{date}&sort=stars&order=desc&per_page=30"),
    ("Hacker News", "Software", "hn", "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=30"),
    ("Bluesky: Simon Willison", "KI", "bsky", "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?actor=simonwillison.net&limit=20"),
    ("Mastodon #ai", "KI", "social", "https://mastodon.social/tags/ai.rss"),
]
FEEDS = """Lobsters|Software|https://lobste.rs/rss
IEEE Spectrum|Engineering|https://spectrum.ieee.org/feeds/feed.rss
MIT Technology Review|KI|https://www.technologyreview.com/feed/
Ars Technica|Engineering|https://feeds.arstechnica.com/arstechnica/index
OpenAI|KI|https://openai.com/news/rss.xml
Google DeepMind|KI|https://deepmind.google/blog/rss.xml
heise online|Software|https://www.heise.de/rss/heise-atom.xml
Quanta Magazine|Forschung|https://www.quantamagazine.org/feed/
Semiconductor Engineering|Chips|https://semiengineering.com/feed/
EE Times|Chips|https://www.eetimes.com/feed/
New Atlas|Engineering|https://newatlas.com/index.rss
Electrek|Energie|https://electrek.co/feed/
pv magazine|Energie|https://www.pv-magazine.com/feed/
TechXplore Robotik|Robotik|https://techxplore.com/rss-feed/robotics-news/
Robohub|Robotik|https://robohub.org/feed/
MIT Maschinenbau|Maschinenbau|https://news.mit.edu/rss/topic/mechanical-engineering
ScienceDaily Engineering|Maschinenbau|https://www.sciencedaily.com/rss/matter_energy/engineering.xml
Interesting Engineering|Engineering|https://interestingengineering.com/feed
Hackaday|Elektrotechnik|https://hackaday.com/blog/feed/"""
SOURCES += [(n, c, "feed", u) for n, c, u in (line.split("|") for line in FEEDS.splitlines())]

def clean(text, limit=400):
    text = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(text or "")))
    return " ".join(text.split())[:limit]

def when(text):
    if not text:
        return None
    try:
        d = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            d = parsedate_to_datetime(text.strip())
        except (TypeError, ValueError):
            return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)

def parse_feed(data):
    """RSS 2.0, RSS 1.0 and Atom."""
    out = []
    for el in ET.fromstring(data).iter():
        if el.tag.split("}")[-1] not in ("item", "entry"):
            continue
        f, link = {}, ""
        for child in el:
            tag = child.tag.split("}")[-1]
            if tag == "link":
                if child.get("rel", "alternate") == "alternate":
                    link = link or child.get("href") or (child.text or "").strip()
            else:
                f.setdefault(tag, "".join(child.itertext()))
        out.append(dict(
            title=clean(f.get("title") or f.get("description"), 200), url=link,
            summary=clean(f.get("summary") or f.get("description") or f.get("content")),
            published=when(f.get("pubDate") or f.get("published") or f.get("updated") or f.get("date"))))
    return out

def parse(kind, data):
    if kind in ("feed", "paper", "social"):
        return parse_feed(data)
    j = json.loads(data)
    if kind == "hf":
        return [dict(title=clean(p["title"], 200), url=f"https://huggingface.co/papers/{p['paper']['id']}",
                     summary=clean(p["paper"].get("summary")), published=when(p.get("publishedAt")),
                     upvotes=p["paper"].get("upvotes", 0)) for p in j]
    if kind == "github":
        return [dict(title=r["full_name"], url=r["html_url"], summary=clean(r.get("description")),
                     published=when(r["created_at"]), stars=r["stargazers_count"],
                     stars_per_day=round(r["stargazers_count"] / max((NOW - when(r["created_at"])).days, 1)))
                for r in j["items"]]
    if kind == "hn":
        return [dict(title=h["title"], url=h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}",
                     summary="", published=when(h["created_at"]), points=h["points"]) for h in j["hits"]]
    out = []
    for entry in j["feed"]:
        p = entry["post"]
        if "reason" in entry:  # repost
            continue
        text = clean(p["record"].get("text"))
        out.append(dict(title=text[:200], summary=text, published=when(p["record"]["createdAt"]),
                        url=f"https://bsky.app/profile/{p['author']['handle']}/post/{p['uri'].split('/')[-1]}"))
    return out

def select(items, kind, seen, reported):
    hours = {"paper": 72, "hf": 72, "github": 24 * 8}.get(kind, 48)
    keep = []
    for it in sorted(items, key=lambda i: i["published"] or NOW, reverse=True):
        url = it["url"]
        it["title"] = " ".join(it["title"].replace("|", "/").split())[:200]
        it["summary"] = it["summary"].replace("|", "/")
        if re.search(r"[\s|\x00-\x1f]", url) or not url.startswith(("http://", "https://")) or url in seen or url in reported or not it["title"]:
            continue
        if it["published"] and NOW - it["published"] > timedelta(hours=hours):
            continue
        seen.add(url)
        keep.append(it)
    return keep if kind in ("hf", "github", "hn") else keep[:12]

def load(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default

def save(path, value):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1))

def urls_in(value):
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "url" and isinstance(v, str):
                yield v
            else:
                yield from urls_in(v)
    elif isinstance(value, list):
        for v in value:
            yield from urls_in(v)

def mark(briefing):
    path = ROOT / "state" / "reported.json"
    old = load(path, [])
    new = urls_in(json.loads(Path(briefing).read_text()))
    save(path, list(dict.fromkeys([*old, *new]))[-5000:])
    # copy the edition into the site and update the archive index
    data = json.loads(Path(briefing).read_text())
    data["date"] = datetime.strptime(data["date"], "%Y-%m-%d").date().isoformat()
    known = {i["url"] for i in load(ROOT / "out" / "candidates.json", {"items": []})["items"]}
    for key in ("top", "early", "rumors", "notes"):
        data[key] = [i for i in data.get(key, []) if i.get("url") in known]
    site = ROOT / "site" / "data"
    target = site / f"{data['date']}.json"
    old_edition = load(target, None)
    if old_edition:  # second run on one day: keep the first edition, add new finds as notes
        extra = [i for k in ("top", "early", "notes") for i in data.get(k, [])]
        old_edition["notes"] = old_edition.get("notes", []) + extra
        old_edition["rumors"] = old_edition.get("rumors", []) + data.get("rumors", [])
        data = old_edition
    save(target, data)
    days = load(site / "index.json", [])
    save(site / "index.json", sorted({*days, data["date"]}, reverse=True))

def collect():
    reported = set(load(ROOT / "state" / "reported.json", []))
    metrics = load(ROOT / "state" / "metrics.json", {})
    seen, items, failed = set(), [], []
    date = (NOW - timedelta(days=7)).date().isoformat()
    for name, category, kind, url in SOURCES:
        try:
            if kind == "paper":
                time.sleep(3)  # arXiv asks for this
            req = urllib.request.Request(url.replace("{date}", date), headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                parsed = parse(kind, r.read())
            if not parsed:
                raise ValueError("keine Einträge")
            for it in select(parsed, kind, seen, reported):
                for key in ("stars", "points", "upvotes"):
                    if key in it:
                        before = metrics.get(it["url"])
                        if before:
                            it["delta"] = it[key] - before["value"]
                        metrics[it["url"]] = {"value": it[key], "date": NOW.date().isoformat()}
                it["published"] = it["published"] and it["published"].isoformat()
                items.append(dict(it, source=name, category=category,
                                  type={"hf": "paper", "bsky": "social", "hn": "forum"}.get(kind, kind)))
        except Exception as e:  # one broken source must not stop the run
            failed.append({"name": name, "error": str(e)[:200]})
    cutoff = (NOW - timedelta(days=30)).date().isoformat()
    save(ROOT / "state" / "metrics.json", {u: m for u, m in metrics.items() if m["date"] >= cutoff})
    save(ROOT / "out" / "candidates.json", {"generated": NOW.isoformat(), "items": items, "failed": failed})
    lines = [f"[{i['category']}|{i['type']}|{i['source']}] {i['title']} | {i['url']} | "
             + " ".join(f"{k}={i[k]}" for k in ("stars", "stars_per_day", "points", "upvotes", "delta") if k in i)
             + f" | {i['summary'][:220]}" for i in items]
    (ROOT / "out" / "candidates.txt").write_text("\n".join(lines))
    print(f"{len(items)} Einträge, {len(failed)} Quellen ausgefallen: {[f['name'] for f in failed]}")

if __name__ == "__main__":
    mark(sys.argv[2]) if sys.argv[1:2] == ["--mark"] else collect()
