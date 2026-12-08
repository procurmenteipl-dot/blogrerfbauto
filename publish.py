import json
import os
import re
from html import unescape
import feedparser
import requests

STATE_FILE = "posted_links.json"
GRAPH_VERSION = "v27.0"

TARGETS = [
    {
        "name": "USA Trend Digest",
        "feed_url": "https://usatrenddigest.blogspot.com/feeds/posts/default?alt=rss",
        "page_id": "692752907566510",
        "page_token": os.environ.get("USA_TREND_TOKEN", ""),
        "hashtags": "#USATrend #TrendingNews #Updates",
    },
    {
        "name": "Global Career And CV Hub",
        "feed_url": "https://globalcareercvhub.blogspot.com/feeds/posts/default?alt=rss",
        "page_id": "145420445964401",
        "page_token": os.environ.get("GLOBAL_CAREER_TOKEN", ""),
        "hashtags": "#Jobs #Career #CVTips",
    },
    {
        "name": "HNS News Live",
        "feed_url": "https://hnsnewslive.blogspot.com/feeds/posts/default?alt=rss",
        "page_id": "1455632764703870",
        "page_token": os.environ.get("HNS_NEWS_TOKEN", ""),
        "hashtags": "#HNSNews #BreakingNews #LatestUpdates",
    },
]


def clean_token(raw_token):
    if not raw_token:
        return ""
    return re.sub(r"\s+", "", raw_token).strip()


def load_posted():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    return set()


def save_posted(posted_set):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(list(posted_set)), f, ensure_ascii=False, indent=2)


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
    posted = load_posted()
    changed = False

    for item in TARGETS:
        token = clean_token(item["page_token"])
        if not token:
            print(f"[SKIP] Missing token for {item['name']}")
            continue

        feed = feedparser.parse(item["feed_url"])
        for entry in reversed(feed.entries):
            link = entry.get("link")
            title = clean_text(entry.get("title", "New Post"))
            raw_desc = entry.get("summary", "") or (
                entry.get("content", [{}])[0].get("value", "")
            )
            summary = clean_text(raw_desc)
            image_url = extract_image_url(entry)
            key = f"{item['page_id']}::{link}"

            if not link or key in posted:
                continue

            try:
                res = publish_post(
                    item["page_id"],
                    token,
                    title,
                    link,
                    summary,
                    image_url,
                    item.get("hashtags", ""),
                )
                posted.add(key)
                changed = True
                print(f"[POSTED] {item['name']} -> {title} ({res.get('id') or res.get('post_id')})")
            except Exception as err:
                print(f"[ERROR] {item['name']} -> {err}")
                continue

    if changed:
        save_posted(posted)


if __name__ == "__main__":
    main()
