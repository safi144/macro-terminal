import os
import json
import smtplib
from email.mime.text import MIMEText
from email.header import Header

ALERT_EMAIL = os.environ.get("ALERT_EMAIL", "").strip()
ALERT_PASSWORD = os.environ.get("ALERT_EMAIL_PASSWORD", "").strip()
SMTP_SERVER = os.environ.get("SMTP_SERVER", "smtp.gmail.com").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "465"))

def check_redlines(data):
    m = data.get("metrics", {})
    spx = m.get("spx", {})
    alerts = []

    # 红线 1：SPX 跌破真实 Gamma 翻转点
    flip = spx.get("gamma_flip") or spx.get("gamma_flip_proxy")
    if spx.get("neg_gamma") and spx.get("val") and flip:
        alerts.append(
            f"🔴 【微观结构破位】SPX ({spx['val']}) 跌破 Gamma 翻转点 ({flip})，进入负 Gamma 高波区！做市商转为顺势助跌，严防流动性踩踏。"
        )

    # 红线 2：VIX / VIX3M > 1.0（期限结构倒挂）
    vix_ratio = m.get("vix_ratio", {}).get("val")
    vix_spot = m.get("vix", {}).get("val")
    if vix_ratio is not None and vix_ratio > 1.0:
        alerts.append(
            f"🔴 【恐慌期限倒挂】VIX/VIX3M = {vix_ratio} (> 1.0)，VIX 现货 {vix_spot}。短期恐慌情绪急剧升温，切忌盲目抄底。"
        )

    # 红线 3：HY OAS > 4.0%（高收益债信用利差警戒）
    hy_oas = m.get("hy_oas", {}).get("val")
    if hy_oas is not None and hy_oas > 4.0:
        alerts.append(
            f"🔴 【信用利差走阔】美国高收益债利差 HY OAS 升至 {hy_oas}% (> 4.0%)，企业融资环境恶化，宏观流动性显著收紧。"
        )

    # 红线 4：10Y 美债收益率 >= 5.0%
    us10y = m.get("us10y", {}).get("val")
    if us10y is not None and us10y >= 5.0:
        alerts.append(
            f"🔴 【无风险利率高压】10 年期美债收益率突破 {us10y}% (>= 5.0%)，对长久期科技股估值构成直接压制。"
        )

    return alerts

def send_email(subject, body):
    msg = MIMEText(body, "plain", "utf-8")
    msg["From"] = ALERT_EMAIL
    msg["To"] = ALERT_EMAIL
    msg["Subject"] = Header(subject, "utf-8")

    with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT, timeout=30) as server:
        server.login(ALERT_EMAIL, ALERT_PASSWORD)
        server.sendmail(ALERT_EMAIL, [ALERT_EMAIL], msg.as_string())
    print("Alert email sent successfully.")

def main():
    if not os.path.exists("data.json"):
        print("data.json not found, skipping alert check.")
        return

    with open("data.json", "r", encoding="utf-8") as f:
        data = json.load(f)

    alerts = check_redlines(data)
    if not alerts:
        print("All 4 redlines are clear. No alert email needed.")
        return

    print(f"Triggered {len(alerts)} redline(s):")
    for a in alerts:
        print(" -", a)

    if not ALERT_EMAIL or not ALERT_PASSWORD:
        print("ALERT_EMAIL or ALERT_EMAIL_PASSWORD not set in Secrets. Skipping email delivery.")
        return

    subject = f"🚨 宏观终端变盘警报：触发 {len(alerts)} 条核心红线 ({data.get('updated_at', '')})"
    body = (
        f"数据时间：{data.get('updated_at')}\n"
        f"宏观风险温度计：{data.get('thermometer')} / 10\n\n"
        f"触发的变盘红线如下：\n" + "\n\n".join(alerts) + "\n\n"
        f"操作纪律：在红线警报解除前，严格控制杠杆与敞口，勿逆势接飞刀。\n"
        f"打开终端查看详情：https://safi144.github.io/macro-terminal/\n"
    )
    try:
        send_email(subject, body)
    except Exception as e:
        print(f"Failed to send alert email: {e}")

if __name__ == "__main__":
    main()
