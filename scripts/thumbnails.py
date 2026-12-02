"""
Save a small thumbnail of each post's image, document cover or video frame.

LinkedIn signs its media links with an expiry date (images last about 20 days,
video about 7), so the dashboard can't point at LinkedIn's servers. Each run
grabs anything new while the link from the latest scrape still works, shrinks
it to 240x180 and keeps it in data/media/<post_id>.webp for good.

  image     the first image
  document  the carousel's cover slide
  video     one still frame (the video itself is never kept)

Video needs ffmpeg. Without it, video posts show a text card instead.
Each thumbnail is fetched once; failures are retried on the next two runs.
"""
import datetime as dt
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urljoin

import requests
from PIL import Image

import hashlib

from common import MEDIA, MEDIA_LINKS_JSON, POSTS_CSV, read_csv

W, H = 240, 180
QUALITY = 55
MAX_TRIES = 3
MAX_AGE_DAYS = 400
STATUS = MEDIA / "status.json"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Referer": "https://www.linkedin.com/",
    "Accept": "image/avif,image/webp,image/*,video/*,*/*;q=0.8",
}


def expiry(url):
    m = re.search(r"[?&]e=(\d+)", url or "")
    return dt.datetime.fromtimestamp(int(m.group(1)), dt.timezone.utc) if m else None


def cover(img):
    """Crop to 4:3 (keeping a little more of the top) and shrink to W x H."""
    img = img.convert("RGB")
    s = max(W / img.width, H / img.height)
    sw, sh = W / s, H / s
    sx = (img.width - sw) / 2
    sy = max(0, (img.height - sh) / 2 * 0.6)
    return img.resize((W, H), Image.LANCZOS, box=(sx, sy, sx + sw, sy + sh))


def save(img, pid):
    cover(img).save(MEDIA / f"{pid}.webp", "WEBP", quality=QUALITY, method=6)


def fetch_image(url, pid):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    save(Image.open(io.BytesIO(r.content)), pid)


def first_frame(path_or_url, out):
    cmd = ["ffmpeg", "-loglevel", "error", "-y"]
    if str(path_or_url).startswith("http"):
        cmd += ["-headers", f"Referer: {HEADERS['Referer']}\r\nUser-Agent: {HEADERS['User-Agent']}\r\n"]
    cmd += ["-i", str(path_or_url), "-frames:v", "1", "-q:v", "3", str(out)]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if p.returncode != 0 or not out.exists():
        raise RuntimeError((p.stderr or "ffmpeg failed").strip().splitlines()[-1][:160])


def fetch_video(url, pid):
    """LinkedIn serves video as an HLS playlist. Try ffmpeg directly; if it won't
    follow LinkedIn's playlist, download the first chunk of the smallest stream ourselves."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not installed")
    with tempfile.TemporaryDirectory() as tmp:
        frame = __import__("pathlib").Path(tmp) / "frame.jpg"
        try:
            first_frame(url, frame)
        except Exception:
            text = requests.get(url, headers=HEADERS, timeout=30).text
            if "#EXT-X-STREAM-INF" in text:
                variants, lines = [], text.splitlines()
                for i, line in enumerate(lines):
                    if line.startswith("#EXT-X-STREAM-INF"):
                        bw = int((re.search(r"BANDWIDTH=(\d+)", line) or [0, 0])[1] or 0)
                        variants.append((bw, urljoin(url, lines[i + 1].strip())))
                url = sorted(variants)[0][1]
                text = requests.get(url, headers=HEADERS, timeout=30).text
            init = re.search(r'#EXT-X-MAP:URI="([^"]+)"', text)
            seg = next((l.strip() for l in text.splitlines() if l.strip() and not l.startswith("#")), None)
            if not seg:
                raise RuntimeError("no video segments in playlist")
            blob = b""
            if init:
                blob += requests.get(urljoin(url, init.group(1)), headers=HEADERS, timeout=30).content
            blob += requests.get(urljoin(url, seg), headers=HEADERS, timeout=60).content
            chunk = __import__("pathlib").Path(tmp) / "chunk.mp4"
            chunk.write_bytes(blob)
            first_frame(chunk, frame)
        save(Image.open(frame), pid)


def main():
    MEDIA.mkdir(parents=True, exist_ok=True)
    status = json.loads(STATUS.read_text()) if STATUS.exists() else {}
    now = dt.datetime.now(dt.timezone.utc)
    cutoff = (now - dt.timedelta(days=MAX_AGE_DAYS)).date().isoformat()
    counts = {"made": 0, "held": 0, "expired": 0, "failed": 0, "gave_up": 0}
    reasons = {}
    links = json.loads(MEDIA_LINKS_JSON.read_text()) if MEDIA_LINKS_JSON.exists() else {}
    for p in read_csv(POSTS_CSV):
        pid = p["post_id"]
        link = links.get(pid) or {}
        url, kind = link.get("url"), link.get("kind")
        if p["post_type"] == "Simple repost" or not url or p["posted_date"] < cutoff:
            continue
        # A fingerprint of the link, not the link: the repo may be public and links are signed.
        key = hashlib.sha256(url.split("?")[0].encode()).hexdigest()[:16]
        if (MEDIA / f"{pid}.webp").exists():
            counts["held"] += 1
            continue
        st = status.get(pid, {})
        if st.get("tries", 0) >= MAX_TRIES and st.get("key") == key:
            counts["gave_up"] += 1
            continue
        exp = expiry(url)
        if exp and exp < now:
            counts["expired"] += 1
            continue
        try:
            (fetch_video if kind == "video" else fetch_image)(url, pid)
            status.pop(pid, None)
            counts["made"] += 1
        except Exception as e:
            # Never log or store the link itself: it's signed and the repo or logs may be public.
            why = f"{kind}: {type(e).__name__}: " + re.sub(r"https?://\S+", "<link>", str(e))[:120]
            tries = st.get("tries", 0) + 1 if st.get("key") == key else 1
            status[pid] = {"tries": tries, "key": key, "why": why, "at": now.date().isoformat()}
            reasons[why] = reasons.get(why, 0) + 1
            counts["failed"] += 1
    STATUS.write_text(json.dumps(status, indent=1, sort_keys=True))
    print("thumbnails: {made} new, {held} already held, {expired} links already expired, "
          "{failed} failed, {gave_up} given up after {t} tries".format(t=MAX_TRIES, **counts))
    for why, n in sorted(reasons.items(), key=lambda kv: -kv[1])[:5]:
        print(f"thumbnails: {n} x {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
