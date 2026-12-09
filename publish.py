import json
import os
import re
from html import unescape
import feedparser
import requests

STATE_FILE = "posted_links.json"
GRAPH_VERSION = "v27.0"
SYSTEM_TOKEN = re.sub(r"\s+", "", os.environ.get("FB_SYSTEM_TOKEN", "")).strip()

BLOGS = [
    {
        "name": "USA Trend Digest",
        "feed_url": "https://usatrenddigest.blogspot.com/feeds/posts/default?alt=rss",
        "hashtags": "#USATrend #TrendingNews #Updates",
    },
    {
        "name": "Global Career And CV Hub",
        "feed_url": "https://globalcareerandcvhub.blogspot.com/feeds/posts/default?alt=rss",
        "hashtags": "#Jobs #Career #CVTips",
    },
    {
        "name": "HNS News Live",
        "feed_url": "https://hnsnewslive.blogspot.com/feeds/posts/default?alt=rss",
        "hashtags": "#HNSNews #BreakingNews #LatestUpdates",
    },
]

# یہاں اپنے تمام 10-15 پیجز کی IDs شامل کریں
PAGES = [
    {"name": "USA Trend Digest", "page_id": "692752907566510"},
    {"name": "Global Career And CV Hub", "page_id": "145420445964401"},
    {"name": "HNS News Live", "page_id": "1455632764703870"},
    # {"name": "Page 4 Name", "page_id": "PAGE_4_ID"},
    # {"name": "Page 5 Name", "page_id": "PAGE_5_ID"},
]


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return set(data.get("posted", [])), set(data.get("initialized_pages", []))
            return set(data), set()
    return set(), set()


def save_state(posted_set, initialized_pages_set):
    payload = {
        "initialized_pages": sorted(list(initialized_pages_set)),
        "posted": sorted(list(posted_set)),
    }
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def fetch_page_tokens(system_token):
    tokens = {}
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/me/accounts"
    params = {"fields": "id,name,access_token", "limit": 100, "access_token": system_token}
    while url:
        resp = requests.get(url, params=params, timeout=30)
        if not resp.ok:
            raise RuntimeError(f"Failed to fetch pages ({resp.status_code}): {resp.text}")
        body = resp.json()
        for item in body.get("data", []):
            if item.get("id") and item.get("access_token"):
                tokens[str(item["id"])] = item["access_token"]
        url = body.get("paging", {}).get("next")
        params = None
    return tokens


def clean_text(raw_html):
    if not raw_html:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw_html)
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def extract_image_url(entry):
    for key in ("media_thumbnail", "media_content"):
        items = entry.get(key)
        if items and isinstance(items, list) and items[0].get("url"):
            return items[0]["url"]

    for enc in entry.get("enclosures", []):
        if str(enc.get("type", "")).startswith("image/") and enc.get("href"):
            return enc["href"]

    html_chunks = []
    if entry.get("summary"):
        html_chunks.append(entry["summary"])
    for c in entry.get("content", []):
        if c.get("value"):
            html_chunks.append(c["value"])

    match = re.search(
        r'<img[^>]+src=["\']([^"\']+)["\']', "\n".join(html_chunks), re.IGNORECASE
    )
    if match:
        img_url = unescape(match.group(1))
        img_url = re.sub(r"/s\d+(-c)?/", "/s1600/", img_url)
        img_url = re.sub(r"=s\d+(-c)?", "=s1600", img_url)
        return img_url

    return None


def build_caption(title, summary, link, hashtags):
    short_summary = summary[:180].rstrip()
    if len(summary) > 180:
        short_summary += "..."
    parts = [f"📌 {title}"]
    if short_summary:
        parts.append(short_summary)
    parts.append(f"🔗 Read More: {link}")
    if hashtags:
        parts.append(hashtags)
    return "\n\n".join(parts)


def publish_post(page_id, page_token, title, link, summary, image_url, hashtags):
    caption = build_caption(title, summary, link, hashtags)
    if image_url:
        url = f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/photos"
        payload = {"url": image_url, "caption": caption, "access_token": page_token}
    else:
        url = f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/feed"
        payload = {"message": caption, "link": link, "access_token": page_token}

    resp = requests.post(url, data=payload, timeout=40)
    if not resp.ok:
        raise RuntimeError(f"FB API {resp.status_code}: {resp.text}")
    return resp.json()


def main():
    if not SYSTEM_TOKEN:
        raise RuntimeError("FB_SYSTEM_TOKEN secret is missing.")

    page_tokens = fetch_page_tokens(SYSTEM_TOKEN)
    print(f"[INFO] Loaded access tokens for {len(page_tokens)} pages.")

    posted, initialized_pages = load_state()
    changed = False

    # تینوں بلاگز کی فیڈز اکٹھی کریں
    all_feeds = []
    for blog in BLOGS:
        feed = feedparser.parse(blog["feed_url"])
        entries = list(reversed(feed.entries))
        print(f"[CHECK] {blog['name']} -> {len(entries)} entries in feed")
        all_feeds.append((blog, entries))

    for page in PAGES:
        page_id = str(page["page_id"]).strip()
        page_name = page["name"]
        token = page_tokens.get(page_id)

        if not token:
            print(f"[SKIP] No token found for {page_name} ({page_id}) - assign this page to System User.")
            continue

        # پہلی بار ہر پیج کی پرانی پوسٹس ریکارڈ ہوں گی (پبلش نہیں ہوں گی)
        if page_id not in initialized_pages:
            count = 0
            for _, entries in all_feeds:
                for entry in entries:
                    link = entry.get("link")
                    if link:
                        posted.add(f"{page_id}::{link}")
                        count += 1
            initialized_pages.add(page_id)
            changed = True
            print(f"[BASELINE] {page_name} -> {count} existing posts recorded without publishing.")
            continue

        for blog, entries in all_feeds:
            for entry in entries:
                link = entry.get("link")
                key = f"{page_id}::{link}"
                if not link or key in posted:
                    continue

                title = clean_text(entry.get("title", "New Post"))
                raw_desc = entry.get("summary", "") or (
                    entry.get("content", [{}])[0].get("value", "")
                )
                summary = clean_text(raw_desc)
                image_url = extract_image_url(entry)

                try:
                    res = publish_post(
                        page_id,
                        token,
                        title,
                        link,
                        summary,
                        image_url,
                        blog.get("hashtags", ""),
                    )
                    posted.add(key)
                    changed = True
                    print(
                        f"[POSTED] {page_name} <- [{blog['name']}] {title} "
                        f"({res.get('id') or res.get('post_id')})"
                    )
                except Exception as err:
                    print(f"[ERROR] {page_name} <- [{blog['name']}] {err}")
                    continue

    if changed:
        save_state(posted, initialized_pages)


if __name__ == "__main__":
    main()
