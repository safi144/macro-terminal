import os
import json
import time
import datetime
import urllib.parse
import xml.etree.ElementTree as ET
import requests

GROUPS = [
    {
        "id": "macro",
        "name": "宏观大咖",
        "queries": [
            '("David Woo" OR "Michael Howell" OR "Luke Gromen" OR "Michael Hartnett" OR "Howard Marks") (interview OR podcast OR macro OR liquidity OR market) when:7d'
        ]
    },
    {
        "id": "founders",
        "name": "原装创始人",
        "queries": [
            '("Jensen Huang" OR "Mark Zuckerberg" OR "Elon Musk" OR "Dario Amodei" OR "Alex Karp" OR "Palmer Luckey") (interview OR podcast OR CNBC OR Bloomberg OR keynote) when:7d',
            '("Tobi Lutke" OR "Brian Chesky" OR "Matthew Prince" OR "Marcos Galperin" OR "Adam Foroughi") (interview OR podcast OR CNBC OR Bloomberg) when:7d'
        ]
    },
    {
        "id": "transformers",
        "name": "重塑者",
        "queries": [
            '("Satya Nadella" OR "Lisa Su" OR "Hock Tan" OR "Andy Jassy") (interview OR podcast OR CNBC OR Bloomberg) when:7d',
            '("Matt Murphy" OR "Larry Culp" OR "Marc Rowan" OR "Brian Niccol") (interview OR podcast OR CNBC OR Bloomberg) when:7d'
        ]
    },
    {
        "id": "stewards",
        "name": "守护者",
        "queries": [
            '("Tim Cook" OR "Jamie Dimon" OR "Greg Abel" OR "Sundar Pichai") (interview OR podcast OR CNBC OR Bloomberg) when:7d',
            '("Doug McMillon" OR "Dave Ricks" OR "Ted Sarandos" OR "Ron Vachris") (interview OR podcast OR CNBC OR Bloomberg) when:7d'
        ]
    }
]

def fetch_rss(query, max_items=10):
    encoded = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9"
    }
    items = []
    for attempt in range(2):
        try:
            r = requests.get(url, headers=headers, timeout=15)
            if r.status_code != 200:
                print(f"RSS HTTP {r.status_code} for query")
                time.sleep(3)
                continue
            root = ET.fromstring(r.content)
            for item in root.findall("./channel/item")[:max_items]:
                title = item.findtext("title") or ""
                link = item.findtext("link") or ""
                pub_date = item.findtext("pubDate") or ""
                source_el = item.find("source")
                source = source_el.text if source_el is not None else "News"
                if " - " in title:
                    title = title.rsplit(" - ", 1)[0]
                date_str = pub_date[:16] if pub_date else ""
                items.append({
                    "title": title.strip(),
                    "link": link.strip(),
                    "source": source.strip(),
                    "date": date_str
                })
            if items:
                break
        except Exception as e:
            print(f"RSS error (attempt {attempt + 1}): {e}")
            time.sleep(3)
    return items

def main():
    result = {
        "updated_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "groups": []
    }
    total_count = 0
    for g in GROUPS:
        seen = set()
        merged = []
        for q in g["queries"]:
            for it in fetch_rss(q, max_items=8):
                key = it["title"].lower()[:50]
                if key not in seen:
                    seen.add(key)
                    merged.append(it)
            # 每次请求间隔 2 秒，避免触发 Google News 限流
            time.sleep(2)
        total_count += len(merged[:12])
        result["groups"].append({
            "id": g["id"],
            "name": g["name"],
            "items": merged[:12]
        })

    # 归零保护：如果本次一条都没抓到，且本地已有旧文件，则保留旧数据不覆盖
    if total_count == 0 and os.path.exists("radar.json"):
        print("Warning: 0 radar items fetched. Keeping existing radar.json.")
        return

    with open("radar.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"Successfully updated radar.json with {total_count} items")

if __name__ == "__main__":
    main()
