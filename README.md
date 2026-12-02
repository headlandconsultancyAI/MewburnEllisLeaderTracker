# Mewburn Ellis spokespeople: LinkedIn dashboard

A monthly dashboard ranking Mewburn Ellis spokespeople by LinkedIn engagement rate. On the 2nd of each month a GitHub Action pulls fresh posts and follower counts from Apify, adds them to the history in this repo, saves thumbnails of any new images, and publishes that month's page to GitHub Pages.

Each page has three tabs:

- **Engagement ranking (month):** everyone who posted their own content that month, ranked by engagement rate
- **Engagement ranking (past 12 months):** everyone with five or more posts of their own over the 12 months
- **Not posted in the past 30 days:** who's gone quiet, and how long since their last post

Every month is kept, so you can link to `archive/2026-10.html` and so on. The repo starts with October 2026 already built.

## Setting it up

You only do this once.

### 1. Set up two tasks in Apify

In Apify Console, save each scraper you've been using as a **task** (open the Actor, set the input, then "Save as a new task").

- **Posts task:** your LinkedIn Posts Scraper Pro, with all the spokespeople's profile URLs. Two settings matter:
  - **Include reposts.** Without them the dashboard can't count simple reposts, and anyone who only reposts drops off entirely.
  - **Cover at least the last two months.** The repo already holds everything back to October 2025, so each run only needs to catch the month just gone, with some overlap.
- **Profiles task:** the LinkedIn Profile Scraper with the same profile URLs, for follower counts.

**Then run each task once in Apify before the first GitHub build.** The first build can reuse those runs (see step 4), and it'll fail if a task has never run.

Each task's ID is on its page in Apify Console, under the API tab. `username~task-name` also works.

### 2. Put this folder on GitHub

Create a new repository and upload everything in this folder, keeping the folder structure.

The `.github` folder is hidden on Mac and Windows by default. If you upload by drag and drop, make sure it goes up too (press Cmd+Shift+. on Mac to show hidden files). Without it there's no monthly refresh.

### 3. Add your Apify token and task IDs

In the repo, go to **Settings > Secrets and variables > Actions**.

- On the **Secrets** tab, add `APIFY_TOKEN`: your token from Apify Console, under Settings > API & Integrations.
- On the **Variables** tab, add:
  - `APIFY_POSTS_TASK`: the posts task ID
  - `APIFY_PROFILES_TASK`: the profiles task ID

### 4. Turn on GitHub Pages and run it

1. **Settings > Pages:** set Source to "Deploy from a branch", branch `main`, folder `/docs`. After a minute the October page is live at the address GitHub shows you.
2. **Actions tab:** if GitHub asks, enable workflows.
3. Open **Monthly dashboard refresh** and click **Run workflow**. Tick "Reuse each Apify task's last successful run" for this first go, so it uses the runs from step 1. Leave the month blank and it builds the month just gone.

From then on it runs by itself at 06:17 UK time (07:17 in summer) on the 2nd of every month.

## Running it by hand

Under **Actions > Monthly dashboard refresh > Run workflow** you can:

- **Rebuild a particular month:** put it in the month box, e.g. `2026-11`. Older months go into the archive without replacing the latest page.
- **Rebuild without scraping:** tick "Don't touch Apify at all", for example after editing a spokesperson's name.
- **Reuse the last Apify runs:** tick "Reuse each Apify task's last successful run" if you've already run the tasks in Apify and don't want to pay for another run.

## Adding or changing spokespeople

- **To add someone,** put their profile URL in both Apify tasks. The next run adds them to `config/spokespeople.csv` under the name on their LinkedIn profile.
- **To change how a name shows** (say "Dr. Urs Ferber" to "Urs Ferber"), edit the name in `config/spokespeople.csv`. Past posts keep the old name until you also update `data/posts.csv`, so it's easiest to do this before someone has much history.
- **To drop someone,** take them out of both Apify tasks. Their past posts stay in the 12-month view until they age out.

## How the numbers work

- **Engagement** is reactions + comments + shares on a post.
- **Engagement rate** is a person's average engagement per post, divided by their followers. Only their own posts count (originals and quote reposts). Simple reposts are left out, because that engagement belongs to whoever wrote the original.
- **Most engaging post type** is the format with the highest average engagement rate across the team, among types with at least 10 posts in the period. In a quiet month where no type gets there, the page leaves that sentence out.
- **Each post is classified the first time it's seen:** original, quote repost or simple repost. Later runs refresh its reactions, comments and shares.
- **Posts from the last few days of a month** have had less time to collect reactions. The page footer says when the data was captured.

## Thumbnails

LinkedIn's media links expire: images after about 20 days, video after about 7. So each run saves a small 240 x 180 copy of every new post's image, document cover or video still while the link still works, and keeps it in `data/media/`. The page then builds in thumbnails for its top-ten posts.

- **Video** is read with ffmpeg, which GitHub's runners have. Only one still frame is kept, with a play badge on the page.
- **Quote reposts and text posts** have no picture, so they show the opening of the post instead.
- **Failures** are retried on the next two runs, then left alone. The run log says why, but never prints the link itself, because the links are signed.
- **The October 2026 thumbnails** were captured by hand and are already in the repo.

## Privacy

If the repo is public, so is everything in it: each post's text, engagement figures and the thumbnails. That's the same information as on LinkedIn, but gathered in one place.

- **Private repo:** GitHub Pages from a private repo needs a paid GitHub plan, and the page itself is still public unless you're on GitHub Enterprise.
- **Restricted page:** if the page shouldn't be public, host the `docs/` folder behind a login instead, for example Cloudflare Pages with Cloudflare Access.

## What's in the repo

| Path | What it is |
| --- | --- |
| `.github/workflows/monthly.yml` | The monthly job |
| `scripts/fetch_apify.py` | Runs an Apify task and saves its results |
| `scripts/ingest.py` | Classifies posts and adds them to the history |
| `scripts/thumbnails.py` | Saves thumbnails of new images and video |
| `scripts/build.py` | Builds the page for a month |
| `config/spokespeople.csv` | LinkedIn profile ID and display name for each spokesperson |
| `data/posts.csv` | Every post seen so far |
| `data/profiles.csv` | Latest follower counts |
| `data/followers_history.csv` | Follower counts from every run |
| `data/media/` | Thumbnails |
| `templates/` | The page design |
| `docs/` | The published pages |

## Running it on your own computer

You'll need Python 3.10 or later.

```
pip install -r requirements.txt
python scripts/build.py --month 2026-10
```

To pull from Apify as well, set `APIFY_TOKEN` first, then:

```
python scripts/fetch_apify.py --task YOUR_POSTS_TASK --out raw/posts.json
python scripts/fetch_apify.py --task YOUR_PROFILES_TASK --out raw/profiles.json
python scripts/ingest.py --posts raw/posts.json --profiles raw/profiles.json
python scripts/thumbnails.py
python scripts/build.py
```

Video thumbnails need ffmpeg. Without it they're skipped and the page shows a text card.
