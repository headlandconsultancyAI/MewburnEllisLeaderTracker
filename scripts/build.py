"""
Build the dashboard page for one calendar month.

  python scripts/build.py                  # the month that has just ended
  python scripts/build.py --month 2026-10  # any month

Writes docs/archive/YYYY-MM.html, refreshes docs/index.html when this is the
latest month built, and rewrites docs/archive/index.html. Each page is a single
self-contained file: data, thumbnails and logo are built in.
"""
import argparse
import base64
import calendar
import datetime as dt
import html
import json
import re
import sys

from common import DOCS, FOLLOWER_HISTORY_CSV, MEDIA, POSTS_CSV, PROFILES_CSV, TEMPLATES, read_csv

D3 = "https://cdnjs.cloudflare.com/ajax/libs/d3/7.8.5/d3.min.js"
PAGE_COLUMNS = ["post_id", "spokesperson", "post_type", "format", "posted_date",
                "reactions", "comments", "shares", "engagement", "post_url", "excerpt"]


def mon(d):
    return d.strftime("%b")


def day_mon(d):
    return f"{d.day} {mon(d)}"


def span(a, b):
    """'1 to 31 Oct 2026', '30 Jan to 28 Feb 2027' or '1 Nov 2025 to 31 Oct 2026'."""
    if a.year != b.year:
        return f"{day_mon(a)} {a.year} to {day_mon(b)} {b.year}"
    if a.month != b.month:
        return f"{day_mon(a)} to {day_mon(b)} {b.year}"
    return f"{a.day} to {day_mon(b)} {b.year}"


def periods(month):
    y, m = map(int, month.split("-"))
    m_start = dt.date(y, m, 1)
    m_end = dt.date(y, m, calendar.monthrange(y, m)[1])
    y_start = dt.date(y - 1, m, 1) + dt.timedelta(days=calendar.monthrange(y - 1, m)[1])  # first day 11 months back
    r_start = m_end - dt.timedelta(days=29)
    return {
        "M_START": m_start.isoformat(), "M_END": m_end.isoformat(),
        "Y_START": y_start.isoformat(), "R_START": r_start.isoformat(),
        "MONTH_LONG": m_start.strftime("%B %Y"), "MONTH_NAME": m_start.strftime("%B"),
        "MONTH_RANGE": span(m_start, m_end), "YEAR_RANGE": span(y_start, m_end),
        "RECENT_RANGE": span(r_start, m_end),
        "END_LONG": f"{m_end.day} {m_end.strftime('%B %Y')}",
        "END_SHORT": f"{day_mon(m_end)} {m_end.year}", "END_DM": day_mon(m_end),
        "AFTER_END_DM": day_mon(m_end + dt.timedelta(days=1)),
    }


def previous_month(today):
    first = today.replace(day=1)
    return (first - dt.timedelta(days=1)).strftime("%Y-%m")


def top_ids(posts, start, end, n=10):
    own = [p for p in posts if p["post_type"] != "Simple repost" and start <= p["posted_date"] <= end]
    own.sort(key=lambda p: (-int(p["engagement"]), p["posted_date"]))
    return [p["post_id"] for p in own[:n]]


def footer(posts, P, archive_href):
    seen = max((p.get("last_seen") or "" for p in posts), default="")
    fol = max((r["date"] for r in read_csv(FOLLOWER_HISTORY_CSV)), default="")
    fmt = lambda s: dt.date.fromisoformat(s).strftime("%-d %b %Y") if s else "unknown"
    late = ""
    if seen and seen < P["M_END"]:
        late = f" The latest scrape ran before {P['MONTH_NAME']} ended, so the month is incomplete."
    elif seen and seen <= (dt.date.fromisoformat(P["M_END"]) + dt.timedelta(days=10)).isoformat():
        late = f" Engagement was captured on {fmt(seen)}, so posts from the end of {P['MONTH_NAME']} have had less time to build up reactions."
    return (f"Source: LinkedIn posts and profiles scraped with Apify, most recently on {fmt(seen)}. "
            f"Follower counts are from {fmt(fol)}.{late} "
            f'<a href="{archive_href}">Earlier months</a>')


def render(month, archive_href):
    P = periods(month)
    posts = read_csv(POSTS_CSV)
    profiles = read_csv(PROFILES_CSV)
    oldest = (dt.date.fromisoformat(P["Y_START"]) - dt.timedelta(days=366)).isoformat()
    page_posts = [p for p in posts if oldest <= p["posted_date"] <= P["M_END"]]
    num = {"reactions", "comments", "shares", "engagement"}
    data = {
        "posts": {"columns": PAGE_COLUMNS,
                  "rows": [[int(p[c] or 0) if c in num else p[c] for c in PAGE_COLUMNS] for p in page_posts]},
        "profiles": {"columns": ["spokesperson", "followers", "connections"],
                     "rows": [[r["spokesperson"], int(r["followers"] or 0), int(r["connections"] or 0)] for r in profiles]},
    }
    thumbs = {}
    for pid in dict.fromkeys(top_ids(posts, P["M_START"], P["M_END"]) + top_ids(posts, P["Y_START"], P["M_END"])):
        f = MEDIA / f"{pid}.webp"
        if f.exists():
            thumbs[pid] = "data:image/webp;base64," + base64.b64encode(f.read_bytes()).decode()

    page = (TEMPLATES / "page.html").read_text(encoding="utf-8")
    tokens = dict(P, FOOTER=footer(posts, P, archive_href))
    page = re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: tokens[m.group(1)], page)
    assert "{{" not in page, "unfilled placeholder in templates/page.html"

    style_end = page.index("</style>") + len("</style>")
    css, rest = page[:style_end], page[style_end:]
    tag = '<script src="thumbs.js"></script>\n'
    assert rest.count(tag) == 1
    thumbs_js = "window.ME_THUMBS = " + json.dumps(thumbs, separators=(",", ":")) + ";"
    rest = rest.replace(tag, "<script>" + thumbs_js.replace("</", "<\\/") + "</script>\n")
    s = rest.index("<script>\ndash.calc")
    markup, script = rest[:s], rest[s:]
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    title = f"Most engaged spokespeople, {P['MONTH_LONG']} | Mewburn Ellis"
    desc = (f"Mewburn Ellis spokespeople ranked by LinkedIn engagement rate: {P['MONTH_LONG']}, "
            f"the past 12 months, and who hasn't posted in the past 30 days.")
    return f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}">
{(TEMPLATES / "standalone_head.html").read_text(encoding="utf-8")}{css}
</head>
<body>
<div id="dash-root">
{markup}
</div>
<script type="application/json" id="me-data">{blob}</script>
<script src="{D3}"></script>
{(TEMPLATES / "runtime.html").read_text(encoding="utf-8")}{script}
</body>
</html>
""", len(page_posts), len(thumbs)


def archive_index(months):
    items = "\n".join(
        f'    <li><a href="{m}.html">{dt.date.fromisoformat(m + "-01").strftime("%B %Y")}</a></li>'
        for m in sorted(months, reverse=True))
    return f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Spokesperson dashboard archive | Mewburn Ellis</title>
<style>
  body {{ margin: 0; background: #FFFFFF; color: #2E2F33; font-family: Arial, "Helvetica Neue", Helvetica, sans-serif; }}
  main {{ max-width: 40rem; margin: 0 auto; padding: clamp(1rem, 4vw, 3rem); }}
  h1 {{ color: #8F4D6C; font-weight: 300; font-size: clamp(1.5rem, 3vw, 2.1rem); }}
  ul {{ list-style: none; padding: 0; }}
  li {{ border-bottom: 1px solid #E4E4E5; }}
  a {{ display: block; padding: .8rem 0; color: #8F4D6C; text-decoration: none; font-weight: 700; }}
  a:hover {{ text-decoration: underline; }}
  p {{ color: #5A5C61; }}
</style>
</head>
<body>
<main>
  <h1>Most engaged spokespeople: monthly dashboards</h1>
  <p>Each page covers one calendar month, plus the 12 months to its end. <a href="../" style="display:inline;padding:0">Latest dashboard</a></p>
  <ul>
{items}
  </ul>
</main>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--month", help="YYYY-MM; defaults to the month that has just ended")
    args = ap.parse_args()
    month = args.month or previous_month(dt.date.today())
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        sys.exit(f"--month must look like 2026-10, not {month!r}")
    arch = DOCS / "archive"
    arch.mkdir(parents=True, exist_ok=True)
    (DOCS / ".nojekyll").touch()

    page, n_posts, n_thumbs = render(month, "./")
    (arch / f"{month}.html").write_text(page, encoding="utf-8")
    months = sorted(p.stem for p in arch.glob("????-??.html"))
    latest = months[-1]
    if month == latest:
        page, _, _ = render(month, "archive/")
        (DOCS / "index.html").write_text(page, encoding="utf-8")
    (arch / "index.html").write_text(archive_index(months), encoding="utf-8")
    print(f"build: {month}: {n_posts} posts embedded, {n_thumbs} thumbnails"
          + ("; docs/index.html updated" if month == latest else f"; docs/index.html left on {latest}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
