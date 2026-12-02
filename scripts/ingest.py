"""
Classify a LinkedIn Posts Scraper Pro export and merge it into data/posts.csv.

Each post is one of:
  Original       written by the spokesperson
  Quote repost   the spokesperson's own comment on top of someone else's post
  Simple repost  a straight reshare with no added text

Posts already in the history keep their classification; their reactions,
comments, shares and media link are refreshed from the newer scrape. Posts in a
profile's feed that belong to someone outside the list (comments, mentions)
are left out.

Also reads a LinkedIn Profile Scraper export for follower counts.

  python scripts/ingest.py --posts raw/posts.json --profiles raw/profiles.json
"""
import argparse
import datetime as dt
import json
import re
import sys

from common import (MEDIA_LINKS_JSON, POST_COLUMNS, POSTS_CSV, PROFILES_CSV, FOLLOWER_HISTORY_CSV,
                    SPOKESPEOPLE_CSV, norm_name, read_csv, slug_from_url, write_csv)


def load_spokespeople():
    return {r["slug"]: r["name"] for r in read_csv(SPOKESPEOPLE_CSV)}


def same_person(author_name, name):
    a, b = norm_name(author_name), norm_name(name)
    if not a or not b:
        return False
    return a == b or a.startswith(b + " ") or b.startswith(a + " ") or a.startswith(b)


def media_of(x):
    """(kind, url) for the post's first visual, or ('', '')."""
    if x.get("video_url") and isinstance(x["video_url"], str):
        return "video", x["video_url"]
    if x.get("images"):
        return "image", x["images"][0]
    doc = x.get("doc") or {}
    if isinstance(doc, dict) and doc.get("slide_images"):
        return "document", doc["slide_images"][0]
    return "", ""


def post_format(x):
    if x.get("video_url"):
        return "Video"
    if x.get("images"):
        return "Image"
    if x.get("doc"):
        return "Document"
    if x.get("article"):
        return "Article or link"
    return "Text only"


def excerpt(text, n=240):
    t = re.sub(r"\s+", " ", text or "").strip()
    return t[:n] + ("…" if len(t) > n else "")


def classify(x, slug, name, everyone):
    """Return the post type, or None if the post isn't this spokesperson's activity."""
    a = x.get("author") or {}
    if x.get("reposted_by"):
        return "Simple repost"
    if "/groups/" in (a.get("linkedinUrl") or ""):
        poster = (a.get("headline") or "").split(" • ")[0].strip()
        if not same_person(poster, name):
            return None
        return "Quote repost" if x.get("is_repost") else "Original"
    if (a.get("username") or "").lower() == slug or same_person(a.get("name") or x.get("author_name"), name):
        return "Quote repost" if x.get("is_repost") else "Original"
    # A colleague's post showing in this feed without a repost tag: treat as a reshare.
    if any(same_person(a.get("name") or x.get("author_name"), other) for other in everyone if other != name):
        return "Simple repost"
    return None


def guess_name(items):
    """Name for a profile not yet in config/spokespeople.csv."""
    for x in items:
        if x.get("reposted_by") and x["reposted_by"].get("name"):
            return x["reposted_by"]["name"]
    for x in items:
        a = x.get("author") or {}
        if a.get("name") and "/groups/" not in (a.get("linkedinUrl") or ""):
            return a["name"]
    return None


def ingest_posts(raw, people, today):
    history = {r["post_id"]: r for r in read_csv(POSTS_CSV)}
    links = json.loads(MEDIA_LINKS_JSON.read_text()) if MEDIA_LINKS_JSON.exists() else {}
    by_slug = {}
    for x in raw:
        by_slug.setdefault(slug_from_url((x.get("_metadata") or {}).get("source_url")), []).append(x)
    added_people = []
    for slug, items in by_slug.items():
        if slug and slug not in people:
            name = guess_name(items)
            if name:
                people[slug] = name
                added_people.append((slug, name))
    everyone = set(people.values())
    stats = {"new": 0, "refreshed": 0, "skipped": 0}
    for slug, items in by_slug.items():
        name = people.get(slug)
        if not name:
            stats["skipped"] += len(items)
            continue
        for x in items:
            pid = str((x.get("_metadata") or {}).get("post_id") or "")
            if not pid:
                continue
            e = x.get("engagement") or {}
            reactions, comments, shares = int(e.get("total_reactions") or 0), int(e.get("comments") or 0), int(e.get("shares") or 0)
            kind, url = media_of(x)
            if pid in history:
                h = history[pid]
                h.update(reactions=reactions, comments=comments, shares=shares,
                         engagement=reactions + comments + shares, last_seen=today)
                if url and h["post_type"] != "Simple repost":
                    h["media_kind"] = kind
                    links[pid] = {"kind": kind, "url": url}
                stats["refreshed"] += 1
                continue
            ptype = classify(x, slug, name, everyone)
            if not ptype:
                stats["skipped"] += 1
                continue
            fmt = ptype if ptype != "Original" else post_format(x)
            history[pid] = {
                "post_id": pid, "slug": slug, "spokesperson": name, "post_type": ptype,
                "format": fmt, "posted_date": (x.get("posted_at") or "")[:10],
                "reactions": reactions, "comments": comments, "shares": shares,
                "engagement": reactions + comments + shares,
                "post_url": x.get("post_url") or "",
                "excerpt": "" if ptype == "Simple repost" else excerpt(x.get("content")),
                "media_kind": kind if ptype != "Simple repost" else "",
                "first_seen": today, "last_seen": today,
            }
            if url and ptype != "Simple repost":
                links[pid] = {"kind": kind, "url": url}
            stats["new"] += 1
    rows = sorted(history.values(), key=lambda r: (r["posted_date"], r["post_id"]))
    write_csv(POSTS_CSV, rows, POST_COLUMNS)
    MEDIA_LINKS_JSON.parent.mkdir(parents=True, exist_ok=True)
    MEDIA_LINKS_JSON.write_text(json.dumps(links))
    return stats, added_people


def ingest_profiles(raw, people, today):
    rows, missing = [], []
    for p in raw:
        slug = slug_from_url((p.get("originalQuery") or {}).get("query") or p.get("linkedinUrl")) or (p.get("publicIdentifier") or "").lower()
        if slug not in people:
            missing.append(slug)
            continue
        rows.append({"slug": slug, "spokesperson": people[slug],
                     "followers": int(p.get("followerCount") or 0),
                     "connections": int(p.get("connectionsCount") or 0)})
    old = {r["slug"]: r for r in read_csv(PROFILES_CSV)}
    for r in rows:
        old[r["slug"]] = r
    write_csv(PROFILES_CSV, sorted(old.values(), key=lambda r: r["spokesperson"]),
              ["slug", "spokesperson", "followers", "connections"])
    hist = [r for r in read_csv(FOLLOWER_HISTORY_CSV) if r["date"] != today]
    hist += [{"date": today, "slug": r["slug"], "followers": r["followers"]} for r in rows]
    write_csv(FOLLOWER_HISTORY_CSV, hist, ["date", "slug", "followers"])
    return len(rows), missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--posts", nargs="*", default=[], help="Posts Scraper Pro JSON export(s), oldest first")
    ap.add_argument("--profiles", help="Profile Scraper JSON export")
    ap.add_argument("--date", help="Scrape date (YYYY-MM-DD); defaults to today")
    args = ap.parse_args()
    today = args.date or dt.date.today().isoformat()
    people = load_spokespeople()
    for path in args.posts:
        stats, added = ingest_posts(json.load(open(path, encoding="utf-8")), people, today)
        print(f"posts: {path}: {stats['new']} new, {stats['refreshed']} refreshed, {stats['skipped']} not theirs")
        for slug, name in added:
            print(f"posts: new spokesperson added to config: {name} ({slug})")
    write_csv(SPOKESPEOPLE_CSV, [{"slug": s, "name": n} for s, n in sorted(people.items(), key=lambda kv: kv[1])], ["slug", "name"])
    if args.profiles:
        n, missing = ingest_profiles(json.load(open(args.profiles, encoding="utf-8")), people, today)
        print(f"profiles: {n} follower counts updated")
        if missing:
            print("profiles: not in config/spokespeople.csv, ignored: " + ", ".join(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
