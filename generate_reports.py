import os
import json
import time
import datetime
import requests

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MODEL = "gemini-3.5-flash-lite"

def call_gemini(prompt, max_retries=3):
    if not GEMINI_API_KEY:
        print("Missing GEMINI_API_KEY")
        return None

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": GEMINI_API_KEY
    }
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.6}
    }

    for attempt in range(1, max_retries + 1):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=60)
            if r.status_code == 200:
                data = r.json()
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()

            err_msg = r.text[:200].replace(GEMINI_API_KEY, "***")
            print(f"[Attempt {attempt}/{max_retries}] HTTP {r.status_code}: {err_msg}")

            # 遇到 503（拥堵）、429（限流）、500（临时故障）时自动等待重试
            if r.status_code in (429, 500, 503) and attempt < max_retries:
                wait_sec = 10 * attempt
                print(f"Retrying in {wait_sec}s...")
                time.sleep(wait_sec)
            else:
                return None
        except Exception as e:
            safe_err = str(e).replace(GEMINI_API_KEY, "***")
            print(f"[Attempt {attempt}/{max_retries}] Exception: {safe_err}")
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

def is_valid(text):
    return bool(text) and not str(text).startswith("⚠️")

def main():
    macro = load_json("data.json", {})
    radar = load_json("radar.json", {})
    reports = load_json("reports.json", {})
    now_utc = datetime.datetime.utcnow()
    now_str = now_utc.strftime("%Y-%m-%d %H:%M UTC")

    if macro:
        m = macro.get("metrics", {})
        macro_ctx = f"""
- 数据时间：{macro.get('updated_at')}
- 自研宏观风险温度计：{macro.get('thermometer')} / 10
- 距下次月度 OpEx：{macro.get('opex', {}).get('days')} 天 ({macro.get('opex', {}).get('date')})
- 信用与流动性：HY OAS {m.get('hy_oas', {}).get('val')}% (变动 {m.get('hy_oas', {}).get('chg')})｜DXY {m.get('dxy', {}).get('val')} ({m.get('dxy', {}).get('chg')}%)｜2s10s {m.get('s2s10', {}).get('val')}%｜5s30s {m.get('s5s30', {}).get('val')}%
- 利率与通胀：10Y 美债 {m.get('us10y', {}).get('val')}%｜10Y TIPS {m.get('tips10y', {}).get('val')}%｜10Y 盈亏平衡通胀 {m.get('be10y', {}).get('val')}%
- 期权微观结构：SPX {m.get('spx', {}).get('val')} ({m.get('spx', {}).get('chg')}%)，{'负 Gamma 高波区' if m.get('spx', {}).get('neg_gamma') else '正 Gamma 稳定区'}｜VIX {m.get('vix', {}).get('val')}，VIX/VIX3M = {m.get('vix_ratio', {}).get('val')}
- 风险资产与大宗：NDX {m.get('ndx', {}).get('val')} ({m.get('ndx', {}).get('chg')}%，距200日线 {m.get('ndx', {}).get('ma200_dev')}%)｜黄金 ${m.get('gold', {}).get('val')} ({m.get('gold', {}).get('chg')}%)｜布伦特原油 ${m.get('brent', {}).get('val')} ({m.get('brent', {}).get('chg')}%)｜比特币 ${m.get('btc', {}).get('val')} ({m.get('btc', {}).get('chg')}%)
"""
        # 1. 每日宏观速递
        daily_prompt = f"""你是华尔街机构宏观策略师。请根据以下最新数据，撰写一份 30 秒可读完的《每日宏观与微观速递》（中文 Markdown 格式，总字数控制在 350 字以内，犀利精炼、直击要害）：
1. **一句话定调**（用引用块 `>` 写出今日市场核心温度）
2. **核心异动与微观结构**（3 条以内要点，重点看利率、信用利差与 Gamma/VIX 状态）
3. **今日红线盯盘**（列出最需警惕的 1-2 个关键点位）

数据如下：{macro_ctx}"""
        daily_res = call_gemini(daily_prompt)
        if daily_res:
            reports["daily_macro"] = daily_res
            reports["daily_updated_at"] = now_str
        elif not is_valid(reports.get("daily_macro")):
            reports["daily_macro"] = "⚠️ 今日模型高峰期拥堵，将在下次定时任务自动重试（可点右上角按钮手动发给 Gemini 精聊）。"

        # 2. 《The Flow Show》周报
        is_weekend = now_utc.weekday() in (4, 5)
        if is_weekend or not is_valid(reports.get("weekly_flow_show")):
            weekly_prompt = f"""请你扮演美银首席策略师 Michael Hartnett，模仿《The Flow Show》的犀利、反共识、短句节奏感风格，结合以下最新数据撰写本周《私人宏观与微观结构周报》（中文 Markdown 格式），包含：
1. **本周核心一句话（Zeitgeist）**
2. **资产龙虎榜点评（Scores on the Doors）**（用精炼表格或要点）
3. **宏观流动性 vs. 期权微观结构的核心背离（The Biggest Picture）**
4. **下周关键变盘点位与操作纪律（Levels & Discipline）**

数据如下：{macro_ctx}"""
            weekly_res = call_gemini(weekly_prompt)
            if weekly_res:
                reports["weekly_flow_show"] = weekly_res
                reports["weekly_updated_at"] = now_str
            elif not is_valid(reports.get("weekly_flow_show")):
                reports["weekly_flow_show"] = "⚠️ 周报生成时模型拥堵，将在下次定时任务自动重试。"

    # 3. 大咖与 CEO 每日重磅提炼
    if radar and radar.get("groups"):
        lines = []
        for g in radar["groups"]:
            lines.append(f"【{g['name']}】")
            for it in g.get("items", [])[:6]:
                lines.append(f"- {it['title']} ({it['source']}, {it['date']})")
        radar_ctx = "\n".join(lines)
        radar_prompt = f"""请从以下过去 7 天抓取的宏观大咖与美股核心 CEO 动态中，剔除花边与低价值资讯，挑出最值得二级市场关注的 3–5 条重磅发声，用中文 Markdown 输出：
- 每条以 `### 序号. 人物（身份）：事件标题` 开头
- 下面只写两行：**核心动态** + **二级市场影响**（直接点出对相关板块或资产定价的影响，犀利克制）

原始列表如下：
{radar_ctx}"""
        radar_res = call_gemini(radar_prompt)
        if radar_res:
            reports["daily_radar"] = radar_res
            reports["radar_updated_at"] = now_str
        elif not is_valid(reports.get("daily_radar")):
            reports["daily_radar"] = "⚠️ 今日模型高峰期拥堵，将在下次定时任务自动重试（下方原文卡片已正常更新）。"

    with open("reports.json", "w", encoding="utf-8") as f:
        json.dump(reports, f, ensure_ascii=False, indent=2)
    print("Successfully updated reports.json")

if __name__ == "__main__":
    main()
