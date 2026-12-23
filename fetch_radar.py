import os
import json
import time
import datetime
import urllib.parse
import xml.etree.ElementTree as ET
import requests

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MODEL = "gemini-3.5-flash-lite"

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
                    "title_zh": "",
                    "tag": "",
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

def enrich_titles_with_gemini(groups):
    """一次性批量将英文标题译为精炼中文，并打上 2-4 字二级市场标签"""
    if not GEMINI_API_KEY:
        return
    all_items = []
    for g in groups:
        for it in g["items"]:
            all_items.append(it)
    if not all_items:
        return

    lines = [f"{idx}. {it['title']}" for idx, it in enumerate(all_items)]
    prompt = (
        "你是二级市场投研编辑。请将以下英文财经新闻标题逐条翻译成精炼、地道的中文标题，"
        "并为每条打一个 2-4 字的投研标签（例如：利多算力、AI基建、偏鹰预警、提示滞胀、并购动向、财报指引、宏观中性）。\n"
        "请严格返回 JSON 数组，格式为：[{\"id\": 0, \"zh\": \"中文标题\", \"tag\": \"标签\"}]\n\n"
        + "\n".join(lines)
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    headers = {"Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 4096,
            "responseMimeType": "application/json"
        }
    }

    for attempt in range(1, 3):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=60)
            if r.status_code == 200:
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                parsed = json.loads(text)
                for row in parsed:
                    idx = row.get("id")
                    if isinstance(idx, int) and 0 <= idx < len(all_items):
                        all_items[idx]["title_zh"] = str(row.get("zh", "")).strip()
                        all_items[idx]["tag"] = str(row.get("tag", "")).strip()
                print(f"Enriched {len(parsed)} radar titles with Chinese translation & tags.")
                return
            elif r.status_code in (429, 500, 503):
                time.sleep(8 * attempt)
        except Exception as e:
            print(f"Title translation error (attempt {attempt}): {e}")
            time.sleep(5)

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
            time.sleep(2)
        total_count += len(merged[:12])
        result["groups"].append({
            "id": g["id"],
            "name": g["name"],
            "items": merged[:12]
        })

    if total_count == 0 and os.path.exists("radar.json"):
        print("Warning: 0 radar items fetched. Keeping existing radar.json.")
        return

    enrich_titles_with_gemini(result["groups"])

    with open("radar.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"Successfully updated radar.json with {total_count} items")

if __name__ == "__main__":
    main()
