"""Shared paths and helpers for the Mewburn Ellis LinkedIn dashboard."""
import csv
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
MEDIA = DATA / "media"
DOCS = ROOT / "docs"
TEMPLATES = ROOT / "templates"

SPOKESPEOPLE_CSV = CONFIG / "spokespeople.csv"
POSTS_CSV = DATA / "posts.csv"
PROFILES_CSV = DATA / "profiles.csv"
FOLLOWER_HISTORY_CSV = DATA / "followers_history.csv"

POST_COLUMNS = [
    "post_id", "slug", "spokesperson", "post_type", "format", "posted_date",
    "reactions", "comments", "shares", "engagement", "post_url", "excerpt",
    "media_kind", "first_seen", "last_seen",
]

# LinkedIn's signed media links from the latest scrape. Never committed (see .gitignore):
# they only need to live long enough for scripts/thumbnails.py to use them.
RAW = ROOT / "raw"
MEDIA_LINKS_JSON = RAW / "media_links.json"


def slug_from_url(url):
    """'https://www.linkedin.com/in/aled-richards-jones/' -> 'aled-richards-jones'."""
    return (url or "").rstrip("/").split("/")[-1].split("?")[0].lower()


def norm_name(name):
    """Lower-case letters only, so 'Dr. Urs Ferber' and 'Urs Ferber' can be compared."""
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"\b(dr|phd|prof|mr|mrs|ms)\b\.?", " ", s)
    return re.sub(r"[^a-z]+", " ", s).strip()


def read_csv(path):
    if not Path(path).exists():
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def write_csv(path, rows, columns):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
