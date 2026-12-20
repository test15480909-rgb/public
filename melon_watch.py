import json
import os
import time
import urllib.request
import urllib.parse

PROD_ID = os.environ.get("PROD_ID", "214279")
SCHEDULE_NO = os.environ.get("SCHEDULE_NO", "100001")
POC_CODE = os.environ.get("POC_CODE", "")       # 예매 팝업에서 확인 필요
COOKIE = os.environ.get("MELON_COOKIE", "")     # 필수: 브라우저에서 복사
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")
INTERVAL = int(os.environ.get("INTERVAL", "180"))

API_URL = "https://ticket.melon.com/tktapi/product/block/summary.json?v=1"

def check_seats():
    body = urllib.parse.urlencode({
        "prodId": PROD_ID,
        "pocCode": POC_CODE,
        "scheduleNo": SCHEDULE_NO,
    }).encode()
    req = urllib.request.Request(API_URL, data=body, headers={
        "Cookie": COOKIE,                          # 핵심: 반드시 포함
        "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36",
        "Referer": "https://ticket.melon.com/reservation/popup/stepBlock.htm",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Accept": "text/javascript, application/javascript, */*; q=0.01",
    })
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())

def notify(msg):
    if not NTFY_TOPIC:
        return
    urllib.request.urlopen(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=msg.encode("utf-8")
    )

def main():
    while True:
        try:
            data = check_seats()
            summary = data.get("summary", [])
            hits = [s for s in summary if s.get("realSeatCntlk", 0) > 0]
            if hits:
                lines = []
                for s in hits:
                    name = f"{s.get('floorName','')} {s.get('areaName','')}".strip()
                    lines.append(f"{name}: {s['realSeatCntlk']}석")
                notify("\n".join(lines))
            time.sleep(INTERVAL)
        except Exception as e:
            print(f"오류: {e}")
            time.sleep(30)

if __name__ == "__main__":
    main()
