#!/usr/bin/env python3
"""Fetch the Substack RSS feed and write it to data/blog.json for Hugo."""
import html
import json
import os
import re
import ssl
import urllib.error
import urllib.request
from xml.etree import ElementTree as ET

FEED_URL = "https://luulen.substack.com/feed"
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "blog.json")

NAMESPACES = {"dc": "http://purl.org/dc/elements/1.1/",
              "content": "http://purl.org/rss/1.0/modules/content/"}


def cdata_text(node):
    if node is None or node.text is None:
        return ""
    return node.text.strip()


def strip_html(raw):
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def main():
    req = urllib.request.Request(FEED_URL, headers={"User-Agent": "Mozilla/5.0"})
    try:
        # Prefer verified TLS (used in CI); fall back to unverified only if the
        # system lacks CA certs (e.g. stock macOS Python) so local preview works.
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                xml_bytes = resp.read()
        except (ssl.SSLError, urllib.error.URLError) as exc:
            is_ssl = isinstance(getattr(exc, "reason", exc), ssl.SSLError)
            if not is_ssl:
                raise
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=30, context=ctx) as resp:
                xml_bytes = resp.read()
    except Exception as exc:  # keep the site buildable even if the feed is down
        print("feed fetch failed:", exc)
        # Only overwrite data/blog.json if it already has posts (committed source
        # of truth). Otherwise the list would silently disappear on a transient
        # failure (e.g. Substack blocking GitHub Actions); an empty array makes
        # the template's `{{ if $posts }}` omit the entire list.
        try:
            with open(OUT, encoding="utf-8") as fh:
                existing = json.load(fh)
            if existing.get("posts"):
                print("kept existing blog.json with", len(existing["posts"]), "posts")
                return
        except FileNotFoundError:
            pass
        except json.JSONDecodeError:
            pass
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8") as fh:
            json.dump({"posts": []}, fh)
        print("wrote empty blog.json (no existing posts to fall back to)")
        return

    root = ET.fromstring(xml_bytes)
    posts = []
    for item in root.iter("item"):
        link = cdata_text(item.find("link"))
        title = cdata_text(item.find("title"))
        pub_raw = cdata_text(item.find("pubDate"))
        desc_html = cdata_text(item.find("description"))

        # Preview image from the <enclosure> element (Substack puts the post's
        # cover/thumbnail here). Fall back to the channel-level image if absent.
        image = ""
        enclosure = item.find("enclosure")
        if enclosure is not None:
            enc_url = enclosure.get("url", "")
            if enclosure.get("type", "").startswith("image"):
                image = enc_url
        if not image:
            chan_image = root.find("channel/image/url")
            if chan_image is not None:
                image = cdata_text(chan_image)

        date_label = ""
        try:
            import datetime
            from email.utils import parsedate_to_datetime
            date_label = parsedate_to_datetime(pub_raw).strftime("%B %d, %Y")
        except Exception:
            date_label = pub_raw

        posts.append({
            "title": title,
            "link": link,
            "date": date_label,
            "description": strip_html(desc_html),
            "image": image,
        })

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"posts": posts}, fh, ensure_ascii=False, indent=2)
    print(f"wrote {len(posts)} posts to {OUT}")


if __name__ == "__main__":
    main()
