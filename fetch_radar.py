import json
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
    headers = {"User-Agent": "Mozilla/5.0"}
    items = []
    try:
        r = requests.get(url, headers=headers, timeout=15)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        for item in root.findall("./channel/item")[:max_items]:
            title = item.findtext("title") or ""
            link = item.findtext("link") or ""
            pub_date = item.findtext("pubDate") or ""
            source_el = item.find("source")
            source = source_el.text if source_el is not None else "News"
            # 去掉标题末尾重复的来源名
            if " - " in title:
                title = title.rsplit(" - ", 1)[0]
            # 格式化日期
            date_str = pub_date[:16] if pub_date else ""
            items.append({
                "title": title.strip(),
                "link": link.strip(),
                "source": source.strip(),
                "date": date_str
            })
    except Exception as e:
        print(f"RSS error: {e}")
    return items

def main():
    result = {
        "updated_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "groups": []
    }
    for g in GROUPS:
        seen = set()
        merged = []
        for q in g["queries"]:
            for it in fetch_rss(q, max_items=8):
                key = it["title"].lower()[:50]
                if key not in seen:
                    seen.add(key)
                    merged.append(it)
        result["groups"].append({
            "id": g["id"],
            "name": g["name"],
            "items": merged[:12]
        })

    with open("radar.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print("Successfully updated radar.json")

if __name__ == "__main__":
    main()
