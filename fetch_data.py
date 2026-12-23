import os
import json
import math
import time
import datetime
import requests
import yfinance as yf
import pandas as pd

FRED_API_KEY = os.environ.get("FRED_API_KEY", "")

def load_existing_data(path="data.json"):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def get_fred_series(series_id, limit=180):
    if not FRED_API_KEY:
        return None, None, None, []
    url = f"https://api.stlouisfed.org/fred/series/observations?series_id={series_id}&api_key={FRED_API_KEY}&file_type=json&sort_order=desc&limit={limit}"
    try:
        r = requests.get(url, timeout=15).json()
        obs = [o for o in r.get("observations", []) if o["value"] != "."]
        if not obs:
            return None, None, None, []
        latest = float(obs[0]["value"])
        prev_1d = float(obs[min(1, len(obs)-1)]["value"])
        prev_5d = float(obs[min(5, len(obs)-1)]["value"])
        history = [{"date": o["date"], "value": float(o["value"])} for o in reversed(obs)]
        return latest, round(latest - prev_1d, 3), round(latest - prev_5d, 3), history
    except Exception as e:
        print(f"FRED error {series_id}: {e}")
        return None, None, None, []

def get_yf_data(ticker, period="1y", decimals=2):
    try:
        df = yf.download(ticker, period=period, progress=False, auto_adjust=True)
        if df.empty:
            return None, None, None, {}, []
        close = df["Close"]
        if isinstance(close, pd.DataFrame):
            close = close.iloc[:, 0]
        close = close.dropna()
        latest = float(close.iloc[-1])
        prev_1d = float(close.iloc[max(0, len(close) - 2)])
        prev_5d = float(close.iloc[max(0, len(close) - 6)])
        chg_1d = round((latest - prev_1d) / prev_1d * 100, 2) if prev_1d else 0.0
        chg_5d = round((latest - prev_5d) / prev_5d * 100, 2) if prev_5d else 0.0
        ma200 = float(close.rolling(200).mean().iloc[-1]) if len(close) >= 200 else None
        ma20 = float(close.rolling(20).mean().iloc[-1]) if len(close) >= 20 else latest
        history = [{"date": d.strftime("%Y-%m-%d"), "value": round(float(v), decimals)} for d, v in close.items()]
        return round(latest, decimals), chg_1d, chg_5d, {"ma200": round(ma200, decimals) if ma200 else None, "ma20": round(ma20, decimals)}, history
    except Exception as e:
        print(f"YF error {ticker}: {e}")
        return None, None, None, {}, []

def align_diff(hist_a, hist_b, mode="sub", scale=1.0, decimals=2):
    map_b = {p["date"]: p["value"] for p in hist_b}
    res = []
    for p in hist_a:
        d = p["date"]
        if d in map_b and map_b[d] != 0:
            val = (p["value"] - map_b[d]) if mode == "sub" else (p["value"] / map_b[d] * scale)
            res.append({"date": d, "value": round(val, decimals)})
    return res

def get_next_opex():
    today = datetime.date.today()
    for m_offset in [0, 1]:
        year = today.year + (today.month - 1 + m_offset) // 12
        month = (today.month - 1 + m_offset) % 12 + 1
        first_day = datetime.date(year, month, 1)
        days_to_fri = (4 - first_day.weekday()) % 7
        third_fri = first_day + datetime.timedelta(days=days_to_fri + 14)
        if third_fri >= today:
            return third_fri.strftime("%Y-%m-%d"), (third_fri - today).days
    return "", 0

def bs_gamma(S, K, T, r, sigma):
    if S <= 0 or K <= 0 or T <= 0 or sigma <= 0.001:
        return 0.0
    sqrt_t = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * sqrt_t)
    nd1 = math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    return nd1 / (S * sigma * sqrt_t)

def get_spy_options_microstructure(spx_spot, risk_free_rate=0.045, vix_iv=0.18):
    try:
        spy = yf.Ticker("SPY")
        hist = spy.history(period="5d")
        if hist.empty or not spx_spot:
            return None
        spy_spot = float(hist["Close"].iloc[-1])
        ratio = spx_spot / spy_spot

        today = datetime.date.today()
        valid_exps = []
        for exp_str in spy.options:
            exp_date = datetime.datetime.strptime(exp_str, "%Y-%m-%d").date()
            dte = (exp_date - today).days
            if 0 <= dte <= 45:
                valid_exps.append((exp_str, max(dte, 1) / 365.0))

        valid_exps = valid_exps[:6]
        if not valid_exps:
            return None

        contracts = []
        real_iv_cnt = 0
        fallback_iv_cnt = 0
        total_call_oi = 0.0
        total_put_oi = 0.0
        call_gex_by_strike = {}
        put_gex_by_strike = {}
        low_k, high_k = spy_spot * 0.85, spy_spot * 1.15

        for exp_str, T in valid_exps:
            try:
                chain = spy.option_chain(exp_str)
                time.sleep(0.5)
            except Exception:
                continue

            for side, df in [("call", chain.calls), ("put", chain.puts)]:
                if df is None or df.empty:
                    continue
                for _, row in df.iterrows():
                    K = row.get("strike")
                    oi = row.get("openInterest")
                    iv = row.get("impliedVolatility")
                    if pd.isna(K) or pd.isna(oi):
                        continue
                    K, oi = float(K), float(oi)
                    if oi <= 0 or K < low_k or K > high_k:
                        continue
                    if not pd.isna(iv) and 0.02 <= float(iv) <= 3.0:
                        iv = float(iv)
                        real_iv_cnt += 1
                    else:
                        iv = vix_iv
                        fallback_iv_cnt += 1

                    if side == "call":
                        total_call_oi += oi
                    else:
                        total_put_oi += oi

                    contracts.append((side, K, T, oi, iv))
                    g = bs_gamma(spy_spot, K, T, risk_free_rate, iv)
                    gex_1pct = g * oi * 100.0 * spy_spot * spy_spot * 0.01
                    if side == "call":
                        call_gex_by_strike[K] = call_gex_by_strike.get(K, 0.0) + gex_1pct
                    else:
                        put_gex_by_strike[K] = put_gex_by_strike.get(K, 0.0) + gex_1pct

        if not contracts:
            return None

        def calc_net_gex(spot_price):
            net = 0.0
            for side, K, T, oi, iv in contracts:
                g = bs_gamma(spot_price, K, T, risk_free_rate, iv)
                val = g * oi * 100.0 * spot_price * spot_price * 0.01
                net += val if side == "call" else -val
            return net

        spot_net_gex_b = round(calc_net_gex(spy_spot) / 1e8, 2)

        grid = [spy_spot * (0.92 + 0.16 * i / 40.0) for i in range(41)]
        gex_vals = [calc_net_gex(p) for p in grid]
        gamma_flip_spy = None
        for i in range(len(grid) - 1):
            if gex_vals[i] * gex_vals[i + 1] <= 0:
                denom = gex_vals[i + 1] - gex_vals[i]
                gamma_flip_spy = grid[i] - gex_vals[i] * (grid[i + 1] - grid[i]) / denom if denom != 0 else grid[i]
                break

        gamma_flip_spx = round(gamma_flip_spy * ratio, 1) if gamma_flip_spy else None
        call_wall_spx = round(max(call_gex_by_strike, key=call_gex_by_strike.get) * ratio, 0) if call_gex_by_strike else None
        put_wall_spx = round(max(put_gex_by_strike, key=put_gex_by_strike.get) * ratio, 0) if put_gex_by_strike else None
        pc_oi_ratio = round(total_put_oi / total_call_oi, 2) if total_call_oi > 0 else None

        bucket_call, bucket_put = {}, {}
        spx_low, spx_high = spx_spot * 0.94, spx_spot * 1.06

        for K, val in call_gex_by_strike.items():
            spx_k = K * ratio
            if spx_low <= spx_k <= spx_high:
                b = int(round(spx_k / 25.0) * 25)
                bucket_call[b] = bucket_call.get(b, 0.0) + val

        for K, val in put_gex_by_strike.items():
            spx_k = K * ratio
            if spx_low <= spx_k <= spx_high:
                b = int(round(spx_k / 25.0) * 25)
                bucket_put[b] = bucket_put.get(b, 0.0) + val

        all_buckets = sorted(set(bucket_call.keys()) | set(bucket_put.keys()))
        gex_profile = [
            {
                "strike": b,
                "call_gex": round(bucket_call.get(b, 0.0) / 1e8, 2),
                "put_gex": round(-bucket_put.get(b, 0.0) / 1e8, 2)
            }
            for b in all_buckets
        ]

        return {
            "gamma_flip": gamma_flip_spx,
            "net_gex_100m": spot_net_gex_b,
            "call_wall": int(call_wall_spx) if call_wall_spx else None,
            "put_wall": int(put_wall_spx) if put_wall_spx else None,
            "pc_oi_ratio": pc_oi_ratio,
            "gex_profile": gex_profile,
            "is_vix_fallback": fallback_iv_cnt > real_iv_cnt
        }
    except Exception as e:
        print(f"Options microstructure error: {e}")
        return None

def build_scores(assets, key):
    valid = sorted([a for a in assets if a[key] is not None], key=lambda x: x[key], reverse=True)
    return {
        "top": [{"name": a["name"], "chg": a[key]} for a in valid[:3]],
        "bottom": [{"name": a["name"], "chg": a[key]} for a in reversed(valid[-3:])] if len(valid) >= 3 else []
    }

def main():
    old_data = load_existing_data("data.json")

    hy_oas, hy_1d, hy_5d, hy_hist = get_fred_series("BAMLH0A0HYM2")
    us10y, us10y_1d, us10y_5d, us10y_hist = get_fred_series("DGS10")
    tips10y, tips_1d, tips_5d, tips_hist = get_fred_series("DFII10")
    be10y, be_1d, be_5d, be_hist = get_fred_series("T10YIE")
    s2s10, s2s10_1d, s2s10_5d, s2s10_hist = get_fred_series("T10Y2Y")
    us30y, _, _, _ = get_fred_series("DGS30", 30)
    us5y, _, _, _ = get_fred_series("DGS5", 30)
    s5s30 = round(us30y - us5y, 2) if (us30y is not None and us5y is not None) else None

    ndx, ndx_1d, ndx_5d, ndx_ma, ndx_hist = get_yf_data("^NDX")
    spx, spx_1d, spx_5d, spx_ma, spx_hist = get_yf_data("^GSPC")
    dxy, dxy_1d, dxy_5d, _, dxy_hist = get_yf_data("DX-Y.NYB")
    gold, gold_1d, gold_5d, _, gold_hist = get_yf_data("GC=F")
    brent, brent_1d, brent_5d, _, brent_hist = get_yf_data("BZ=F")
    btc, btc_1d, btc_5d, _, btc_hist = get_yf_data("BTC-USD")
    vix, vix_1d, vix_5d, _, vix_hist = get_yf_data("^VIX")
    vix3m, _, _, _, vix3m_hist = get_yf_data("^VIX3M")

    # 新增跨境桥梁：离岸人民币 USD/CNH、中概互联 KWEB、KWEB/NDX 相对强弱比
    usdcnh, usdcnh_1d, usdcnh_5d, _, usdcnh_hist = get_yf_data("USDCNH=X", decimals=4)
    if usdcnh is None:
        usdcnh, usdcnh_1d, usdcnh_5d, _, usdcnh_hist = get_yf_data("CNY=X", decimals=4)
    kweb, kweb_1d, kweb_5d, _, kweb_hist = get_yf_data("KWEB")
    kweb_ndx_hist = align_diff(kweb_hist, ndx_hist, mode="div", scale=1000.0, decimals=3)
    kweb_ndx_val = kweb_ndx_hist[-1]["value"] if kweb_ndx_hist else None
    kweb_ndx_1d = round((kweb_ndx_val - kweb_ndx_hist[-2]["value"]) / kweb_ndx_hist[-2]["value"] * 100, 2) if len(kweb_ndx_hist) >= 2 else None
    kweb_ndx_5d = round((kweb_ndx_val - kweb_ndx_hist[-6]["value"]) / kweb_ndx_hist[-6]["value"] * 100, 2) if len(kweb_ndx_hist) >= 6 else None

    vix_ratio = round(vix / vix3m, 2) if (vix and vix3m) else None
    vix_ratio_hist = align_diff(vix_hist, vix3m_hist, mode="div")
    ndx_vs_ma200 = round((ndx - ndx_ma["ma200"]) / ndx_ma["ma200"] * 100, 2) if (ndx and ndx_ma.get("ma200")) else None

    rf = (us10y / 100.0) if us10y else 0.045
    vix_iv = (vix / 100.0) if vix else 0.18
    opt = get_spy_options_microstructure(spx, risk_free_rate=rf, vix_iv=vix_iv)
    if not opt or not opt.get("gex_profile"):
        old_spx = old_data.get("metrics", {}).get("spx", {})
        old_prof = old_data.get("charts", {}).get("gex_profile", [])
        if old_prof:
            print("Options fetch failed; preserving previous valid GEX profile and walls.")
            opt = {
                "gamma_flip": old_spx.get("gamma_flip"),
                "net_gex_100m": old_spx.get("net_gex_100m"),
                "call_wall": old_spx.get("call_wall"),
                "put_wall": old_spx.get("put_wall"),
                "pc_oi_ratio": old_spx.get("pc_oi_ratio"),
                "gex_profile": old_prof,
                "is_vix_fallback": old_spx.get("is_vix_fallback", False)
            }
        else:
            opt = {}

    gamma_flip_proxy = spx_ma.get("ma20") if spx_ma else None
    real_flip = opt.get("gamma_flip")
    active_flip = real_flip if real_flip is not None else gamma_flip_proxy
    in_neg_gamma = (spx < active_flip) if (spx and active_flip) else False
    opex_date, opex_days = get_next_opex()

    score = 5.0
    if hy_oas:
        score += 1.5 if hy_oas > 4.0 else (0.8 if hy_oas > 3.5 else -0.8)
    if vix_ratio:
        score += 1.5 if vix_ratio > 1.0 else (0.5 if vix_ratio > 0.92 else -0.5)
    if in_neg_gamma:
        score += 1.0
    if tips10y and tips10y > 2.1:
        score += 0.8
    if ndx_vs_ma200 and ndx_vs_ma200 < 0:
        score += 0.7
    thermometer = round(max(0.0, min(10.0, score)), 1)

    assets_perf = [
        {"name": "纳斯达克 100", "chg_1d": ndx_1d, "chg_5d": ndx_5d},
        {"name": "标普 500", "chg_1d": spx_1d, "chg_5d": spx_5d},
        {"name": "中概互联 (KWEB)", "chg_1d": kweb_1d, "chg_5d": kweb_5d},
        {"name": "现货黄金", "chg_1d": gold_1d, "chg_5d": gold_5d},
        {"name": "布伦特原油", "chg_1d": brent_1d, "chg_5d": brent_5d},
        {"name": "比特币 (BTC)", "chg_1d": btc_1d, "chg_5d": btc_5d},
        {"name": "美元指数 (DXY)", "chg_1d": dxy_1d, "chg_5d": dxy_5d},
    ]

    scores_daily = build_scores(assets_perf, "chg_1d")
    scores_weekly = build_scores(assets_perf, "chg_5d")

    data = {
        "updated_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "thermometer": thermometer,
        "opex": {"date": opex_date, "days": opex_days},
        "scores_daily": scores_daily,
        "scores_weekly": scores_weekly,
        "scores_on_the_doors": scores_weekly,
        "metrics": {
            "hy_oas": {"val": hy_oas, "chg_1d": hy_1d, "chg": hy_5d, "unit": "%"},
            "dxy": {"val": dxy, "chg_1d": dxy_1d, "chg": dxy_5d, "unit": ""},
            "s2s10": {"val": s2s10, "chg_1d": s2s10_1d, "chg": s2s10_5d, "unit": "%"},
            "us10y": {"val": us10y, "chg_1d": us10y_1d, "chg": us10y_5d, "unit": "%"},
            "tips10y": {"val": tips10y, "chg_1d": tips_1d, "chg": tips_5d, "unit": "%"},
            "be10y": {"val": be10y, "chg_1d": be_1d, "chg": be_5d, "unit": "%"},
            "s5s30": {"val": s5s30, "chg_1d": None, "chg": None, "unit": "%"},
            "ndx": {"val": ndx, "chg_1d": ndx_1d, "chg": ndx_5d, "ma200_dev": ndx_vs_ma200},
            "spx": {
                "val": spx,
                "chg_1d": spx_1d,
                "chg": spx_5d,
                "gamma_flip": real_flip,
                "gamma_flip_proxy": gamma_flip_proxy,
                "net_gex_100m": opt.get("net_gex_100m"),
                "call_wall": opt.get("call_wall"),
                "put_wall": opt.get("put_wall"),
                "pc_oi_ratio": opt.get("pc_oi_ratio"),
                "is_vix_fallback": opt.get("is_vix_fallback", False),
                "neg_gamma": in_neg_gamma
            },
            "gold": {"val": gold, "chg_1d": gold_1d, "chg": gold_5d},
            "brent": {"val": brent, "chg_1d": brent_1d, "chg": brent_5d},
            "btc": {"val": btc, "chg_1d": btc_1d, "chg": btc_5d},
            "vix": {"val": vix, "chg_1d": vix_1d, "chg": vix_5d},
            "vix_ratio": {"val": vix_ratio},
            "usdcnh": {"val": usdcnh, "chg_1d": usdcnh_1d, "chg": usdcnh_5d},
            "kweb": {"val": kweb, "chg_1d": kweb_1d, "chg": kweb_5d},
            "kweb_ndx": {"val": kweb_ndx_val, "chg_1d": kweb_ndx_1d, "chg": kweb_ndx_5d}
        },
        "charts": {
            "hy_oas": hy_hist[-120:],
            "tips10y": tips_hist[-120:],
            "be10y": be_hist[-120:],
            "s2s10": s2s10_hist[-120:],
            "spx": spx_hist[-120:],
            "gex_profile": opt.get("gex_profile", []),
            "vix_ratio": vix_ratio_hist[-120:],
            "ndx": ndx_hist[-120:],
            "dxy": dxy_hist[-120:],
            "gold": gold_hist[-120:],
            "brent": brent_hist[-120:],
            "btc": btc_hist[-120:],
            "usdcnh": usdcnh_hist[-120:],
            "kweb": kweb_hist[-120:],
            "kweb_ndx": kweb_ndx_hist[-120:]
        }
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("Successfully updated data.json (with China cross-border bridge) | GEX bins:", len(opt.get("gex_profile", [])))

if __name__ == "__main__":
    main()
