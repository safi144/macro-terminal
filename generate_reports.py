import os
import json
import time
import datetime
import requests

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MODEL = "gemini-3.5-flash-lite"

def call_gemini(prompt, use_search=False, min_len=80, max_retries=3):
    if not GEMINI_API_KEY:
        return None
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    headers = {"Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.5, "maxOutputTokens": 8192}
    }
    if use_search:
        payload["tools"] = [{"google_search": {}}]

    for attempt in range(1, max_retries + 1):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=75)
            if r.status_code == 200:
                candidates = r.json().get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                    if len(text) >= min_len:
                        return text
                    print(f"Attempt {attempt}: Output too short ({len(text)} chars): {text!r}")
                if use_search:
                    print("Search grounding returned truncated output, falling back to standard generation.")
                    payload.pop("tools", None)
                    use_search = False
                    time.sleep(3)
                    continue
            elif r.status_code == 400 and use_search:
                print("Search grounding returned 400, falling back to standard generation.")
                payload.pop("tools", None)
                use_search = False
                continue
            elif r.status_code in (429, 500, 503) and attempt < max_retries:
                time.sleep(10 * attempt)
            else:
                print(f"Gemini HTTP {r.status_code}: {r.text[:200]}")
                return None
        except Exception as e:
            print(f"Gemini error (attempt {attempt}): {e}")
            if attempt < max_retries:
                time.sleep(10 * attempt)
            else:
                return None
    return None

def load_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default

def is_valid(text, min_len=80):
    return bool(text) and len(str(text).strip()) >= min_len and not str(text).startswith("⚠️")

def build_radar_context(radar, max_per_group=5):
    if not radar or not radar.get("groups"):
        return "", 0
    lines = []
    item_count = 0
    for g in radar["groups"]:
        items = g.get("items", [])[:max_per_group]
        if items:
            lines.append(f"【{g['name']}】")
            for it in items:
                title_show = it.get("title_zh") or it["title"]
                tag_str = f"[{it['tag']}] " if it.get("tag") else ""
                lines.append(f"- {tag_str}{title_show} ({it['source']}, {it['date']})")
                item_count += 1
    return "\n".join(lines), item_count

def main():
    macro = load_json("data.json", {})
    radar = load_json("radar.json", {})
    reports = load_json("reports.json", {})
    now_utc = datetime.datetime.utcnow()
    now_str = now_utc.strftime("%Y-%m-%d %H:%M UTC")
    today_date = now_utc.strftime("%Y-%m-%d")

    radar_ctx_brief, radar_brief_cnt = build_radar_context(radar, max_per_group=3)
    radar_ctx_full, radar_full_cnt = build_radar_context(radar, max_per_group=5)

    if macro:
        m = macro.get("metrics", {})
        s = m.get("spx", {})
        macro_ctx = f"""
- 当前日期：{today_date}（数据时间：{macro.get('updated_at')}）｜宏观温度计：{macro.get('thermometer')}/10｜距 OpEx：{macro.get('opex', {}).get('days')} 天 ({macro.get('opex', {}).get('date')})
- 信用与利率：HY OAS {m.get('hy_oas', {}).get('val')}% (日变动 {m.get('hy_oas', {}).get('chg_1d')} / 周变动 {m.get('hy_oas', {}).get('chg')})｜10Y 美债 {m.get('us10y', {}).get('val')}% (日 {m.get('us10y', {}).get('chg_1d')} / 周 {m.get('us10y', {}).get('chg')})｜10Y TIPS {m.get('tips10y', {}).get('val')}%｜盈亏平衡通胀 {m.get('be10y', {}).get('val')}%｜2s10s {m.get('s2s10', {}).get('val')}%｜5s30s {m.get('s5s30', {}).get('val')}%
- 期权微观结构：SPX {s.get('val')} (日 {s.get('chg_1d')}% / 周 {s.get('chg')}%)，真实翻转点 {s.get('gamma_flip') or s.get('gamma_flip_proxy')}，净GEX {s.get('net_gex_100m')}亿美元，Put Wall {s.get('put_wall')} / Call Wall {s.get('call_wall')}，P/C OI {s.get('pc_oi_ratio')}，{'负Gamma高波区' if s.get('neg_gamma') else '正Gamma稳定区'}｜VIX {m.get('vix', {}).get('val')}，VIX/VIX3M = {m.get('vix_ratio', {}).get('val')}
- 风险资产与大宗：NDX {m.get('ndx', {}).get('val')} (日 {m.get('ndx', {}).get('chg_1d')}% / 周 {m.get('ndx', {}).get('chg')}%，距200日线 {m.get('ndx', {}).get('ma200_dev')}%)｜DXY {m.get('dxy', {}).get('val')} (日 {m.get('dxy', {}).get('chg_1d')}%)｜黄金 ${m.get('gold', {}).get('val')} (日 {m.get('gold', {}).get('chg_1d')}% / 周 {m.get('gold', {}).get('chg')}%)｜布伦特 ${m.get('brent', {}).get('val')} (日 {m.get('brent', {}).get('chg_1d')}% / 周 {m.get('brent', {}).get('chg')}%)｜BTC ${m.get('btc', {}).get('val')} (日 {m.get('btc', {}).get('chg_1d')}% / 周 {m.get('btc', {}).get('chg')}%)
- 跨境与中国资产：离岸人民币 USD/CNH {m.get('usdcnh', {}).get('val')} (日 {m.get('usdcnh', {}).get('chg_1d')}% / 周 {m.get('usdcnh', {}).get('chg')}%)｜中概互联 KWEB ${m.get('kweb', {}).get('val')} (日 {m.get('kweb', {}).get('chg_1d')}% / 周 {m.get('kweb', {}).get('chg')}%)｜KWEB/NDX 强弱比 {m.get('kweb_ndx', {}).get('val')} (周 {m.get('kweb_ndx', {}).get('chg')}%)
"""
        radar_block = f"\n近期大咖与核心 CEO 雷达精选：\n{radar_ctx_brief}\n" if radar_brief_cnt > 0 else ""

        daily_prompt = f"""你是华尔街机构宏观与期权策略师。请先通过 Google 搜索确认今日（{today_date}）美股交易状态（是否有节假日提前休市或重磅经济数据/政策新闻），再结合以下我私人终端的真实数据与大咖雷达动态，撰写一份极度清晰易读的《每日宏观与微观速递》（中文 Markdown，500 字以内，犀利精炼）：

1. **今日盘面与交易提示**：用引用块 `>` 一句话定调（若遇美股休市或提前休市务必点明）。
2. **核心驱动事件（Why it moved）**：用 2–3 条要点交代驱动隔夜/今日美股、大宗或中概波动的最核心真实催化剂（政策、通胀/经济数据、地缘或巨头动态）。
3. **跨资产与期权微观背离**：把上述新闻情绪，与我的 SPX Gamma 翻转点/多空墙、信用利差（HY OAS）及跨境汇率/中概（USD/CNH, KWEB）做交叉印证。
4. **大咖与 CEO 关键风向**：从下方雷达列表中，精选 1–2 条与当下宏观或科技主线最共振的重磅发声，一句话点出其对二级市场的信号意义。
5. **红线与操作纪律**：给出 1–2 个最核心的防守点位与当下操作纪律。

终端数据如下：{macro_ctx}{radar_block}"""
        daily_res = call_gemini(daily_prompt, use_search=True, min_len=80)
        if daily_res:
            reports["daily_macro"] = daily_res
            reports["daily_updated_at"] = now_str
        elif not is_valid(reports.get("daily_macro")):
            reports["daily_macro"] = "⚠️ 今日模型高峰期拥堵，将在下次定时任务自动重试（可点右上角按钮手动精聊）。"

        is_weekend = now_utc.weekday() in (4, 5, 6)
        if is_weekend or not is_valid(reports.get("weekly_flow_show")):
            weekly_prompt = f"""请你扮演美银首席策略师 Michael Hartnett，模仿《The Flow Show》的犀利、反共识、短句节奏感风格。请先联网检索本周（截至 {today_date}）全球市场最核心的宏观事件与政策催化剂，再重点结合【周变动】、期权微观结构、跨境汇率/中概流向以及大咖雷达重磅发声，撰写本周《私人宏观与微观结构周报》（中文 Markdown）：
1. **本周核心一句话（Zeitgeist）**
2. **本周资产龙虎榜与核心驱动（Scores on the Doors，含美股 vs 中概/汇率及背后催化剂）**
3. **宏观流动性 vs. 期权微观结构的核心背离（The Biggest Picture）**
4. **大咖与核心 CEO 的共识与分歧（Smart Money Voices）**
5. **下周关键变盘点位与操作纪律（Levels & Discipline）**

终端数据如下：{macro_ctx}{radar_block}"""
            weekly_res = call_gemini(weekly_prompt, use_search=True, min_len=150)
            if weekly_res:
                reports["weekly_flow_show"] = weekly_res
                reports["weekly_updated_at"] = now_str
            elif not is_valid(reports.get("weekly_flow_show")):
                reports["weekly_flow_show"] = "⚠️ 周报生成时模型拥堵，将在下次定时任务自动重试。"

    if radar_full_cnt > 0:
        radar_prompt = f"""请从以下过去 7 天精选的宏观大咖与美股核心 CEO 动态中，挑出最值得二级市场关注的 3–5 条重磅发声，用中文 Markdown 输出：
- 每条以 `### 序号. 人物（身份）：事件标题` 开头
- 下面只写两行：**核心动态** + **二级市场影响**（犀利克制）

精选列表如下：
{radar_ctx_full}"""
        radar_res = call_gemini(radar_prompt, use_search=False, min_len=80)
        if radar_res:
            reports["daily_radar"] = radar_res
            reports["radar_updated_at"] = now_str
    else:
        print("Radar has 0 items; skipping AI summary to preserve previous report.")

    with open("reports.json", "w", encoding="utf-8") as f:
        json.dump(reports, f, ensure_ascii=False, indent=2)
    print("Successfully updated reports.json")

if __name__ == "__main__":
    main()
