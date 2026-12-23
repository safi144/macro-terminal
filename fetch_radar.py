import os
import re
import json
import time
import datetime
import urllib.parse
import xml.etree.ElementTree as ET
import requests

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MODEL = "gemini-3.5-flash-lite"
MAX_ITEMS_PER_GROUP = 5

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

def fallback_dedup(items, limit=MAX_ITEMS_PER_GROUP):
    """兜底去重：当 AI 接口不可用时，按英文关键词重合度去重并截断"""
    kept = []
    kept_tokens = []
    for it in items:
        tokens = set(re.findall(r"[a-z0-9]{4,}", it["title"].lower()))
        is_dup = False
        for prev in kept_tokens:
            if tokens and prev:
                overlap = len(tokens & prev) / min(len(tokens), len(prev))
                if overlap >= 0.45:
                    is_dup = True
                    break
        if not is_dup:
            kept.append(it)
            kept_tokens.append(tokens)
        if len(kept) >= limit:
            break
    return kept

def curate_and_translate_group(group_name, raw_items):
    """用 AI 对单个分组进行：同事件合并去重 + 剔除水文 + 精选 Top 5 + 中文翻译与打标"""
    if not raw_items:
        return []
    if not GEMINI_API_KEY:
        return fallback_dedup(raw_items)

    lines = [
        f"{idx}. [{it['source']}] {it['title']} ({it['date']})"
        for idx, it in enumerate(raw_items)
    ]
    prompt = f"""你是顶级买方投研主编。以下是【{group_name}】分组过去 7 天抓到的 {len(raw_items)} 条原始英文新闻。
请你执行严格的“去重与精选”，只保留最有价值的独立事件：
1. **同事件强制合并**：如果多条新闻都在报道同一位人物的同一场访谈、同一份报告或同一个观点，**只能保留 1 条**（优先选择 Bloomberg、Reuters、CNBC、WSJ、FT 等一线权威媒体，舍弃 Motley Fool、博客等二道贩子）。
2. **剔除噪音**：删除纯花边、标题党、毫无增量信息的凑数文章。
3. **数量上限**：最多精选 **{MAX_ITEMS_PER_GROUP} 条**（如果高质量独立事件不足 {MAX_ITEMS_PER_GROUP} 条，宁缺毋滥，不要硬凑）。
4. **翻译与打标**：将保留下来的新闻翻译为精炼地道的中文标题，并打一个 2-4 字投研标签（如：利多算力、宏观预警、AI基建、偏鹰表态、财报指引、战略动向）。

请严格返回纯 JSON 数组，格式如下：
[{{"id": 0, "zh": "精炼中文标题", "tag": "标签"}}]

原始列表：
""" + "\n".join(lines)

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    headers = {"Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 8192,
            "responseMimeType": "application/json"
        }
    }

    for attempt in range(1, 3):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=60)
            if r.status_code == 200:
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                if text.startswith("```"):
                    text = text.strip("`").replace("json\n", "", 1).strip()
                parsed = json.loads(text)
                curated = []
                used_ids = set()
                for row in parsed:
                    idx = row.get("id")
                    if isinstance(idx, int) and 0 <= idx < len(raw_items) and idx not in used_ids:
                        used_ids.add(idx)
                        item = dict(raw_items[idx])
                        item["title_zh"] = str(row.get("zh", "")).strip()
                        item["tag"] = str(row.get("tag", "")).strip()
                        curated.append(item)
                        if len(curated) >= MAX_ITEMS_PER_GROUP:
                            break
                if curated:
                    print(f"[{group_name}] Curated {len(raw_items)} -> {len(curated)} unique items.")
                    return curated
            elif r.status_code in (429, 500, 503):
                time.sleep(8 * attempt)
        except Exception as e:
            print(f"[{group_name}] Curate error (attempt {attempt}): {e}")
            time.sleep(4)

    return fallback_dedup(raw_items)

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

        raw_candidates = merged[:15]
        curated_items = curate_and_translate_group(g["name"], raw_candidates)
        total_count += len(curated_items)
        result["groups"].append({
            "id": g["id"],
            "name": g["name"],
            "items": curated_items
        })
        time.sleep(1.5)

    if total_count == 0 and os.path.exists("radar.json"):
        print("Warning: 0 radar items fetched. Keeping existing radar.json.")
        return

    with open("radar.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"Successfully updated radar.json with {total_count} curated items.")

if __name__ == "__main__":
    main()
