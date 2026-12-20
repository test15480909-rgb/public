"""멜론티켓 좌석 알리미 (안드로이드 Termux용, 계속 실행)

YOASOBI 고양 2027-04-17 19:30 회차의 플로어 F1~F19 구역을 차례로 확인하고,
선택 가능한 좌석이 새로 생기면 ntfy로 폰에 알림을 보낸다. 예매는 직접 한다.

실행 예:
  NTFY_TOPIC=내토픽 python melon_watch.py
"""
import datetime
import json
import os
import time
import urllib.request

# ===== 설정 (환경변수로 바꿀 수 있음) =====
PROD_ID = os.environ.get("PROD_ID", "214279")          # 공연 번호
SCHEDULE_NO = os.environ.get("SCHEDULE_NO", "100001")  # 회차 (2027-04-17 19:30)
# 구역 이름 → blockId (PC에서 직접 확인한 값: F1=229 ... F19=247)
BLOCKS = {f"F{i}": 228 + i for i in range(1, 20)}
NEED = int(os.environ.get("NEED", "1"))                # 한 구역 안에서 필요한 빈 좌석 수
ROUND_INTERVAL = int(os.environ.get("INTERVAL", "180"))  # 한 바퀴(19구역) 도는 간격(초)
GAP = float(os.environ.get("GAP", "2"))                # 구역 사이 쉬는 시간(초)
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")
MELON_COOKIE = os.environ.get("MELON_COOKIE", "")      # 로그인 없이 안 될 때만 넣기
LOCAL_DIR = os.environ.get("LOCAL_DIR", "")            # 테스트용
# ======================================

URL = ("https://ticket.melon.com/tktapi/product/seat/seatMapList.json"
       "?callback=getSeatListCallBack&v=1&prodId={p}&scheduleNo={s}&blockId={b}"
       "&pocCode=SC0002&corpCodeNo=")
KST = datetime.timezone(datetime.timedelta(hours=9))


def now():
    return datetime.datetime.now(KST).strftime("%H:%M:%S")


def parse_jsonp(text):
    return json.loads(text[text.index("(") + 1: text.rindex(")")])


def fetch(block_id):
    if LOCAL_DIR:
        with open(os.path.join(LOCAL_DIR, f"{block_id}.txt"), encoding="utf-8") as f:
            return parse_jsonp(f.read())
    headers = {
        "Accept": "text/javascript, application/javascript, */*; q=0.01",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36",
        "Referer": "https://ticket.melon.com/reservation/popup/stepBlock.htm",
        "X-Requested-With": "XMLHttpRequest",
    }
    if MELON_COOKIE:
        headers["Cookie"] = MELON_COOKIE
    req = urllib.request.Request(URL.format(p=PROD_ID, s=SCHEDULE_NO, b=block_id), headers=headers)
    with urllib.request.urlopen(req, timeout=20) as r:
        return parse_jsonp(r.read().decode("utf-8"))


def free_seats(data):
    """선택 가능한 좌석 목록.
    실제 데이터로 확인: 빈자리는 sid("158_299")·sn·gd·gn("R석")이 채워져 있고,
    팔린 좌석은 rn(열)과 좌표만 있고 나머지는 null이다.
    """
    seats = []
    for block in data["seatData"]["st"]:
        for s in block.get("ss", []):
            if s.get("sid"):
                seats.append(f"{s.get('rn')}열 {s.get('sn') or s.get('snm') or '?'}번")
    return seats


def notify(title, message):
    print(f"[{now()}] 알림: {title} / {message}")
    if not NTFY_TOPIC:
        return
    body = json.dumps({"topic": NTFY_TOPIC, "title": title, "message": message,
                       "priority": 5, "tags": ["rotating_light"]}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(
            "https://ntfy.sh/", data=body, headers={"Content-Type": "application/json"}),
            timeout=20).read()
    except Exception as e:
        print(f"[{now()}] ntfy 전송 실패: {e}")


def main():
    print(f"멜론 좌석 알리미 시작: {', '.join(BLOCKS)} / {ROUND_INTERVAL}초마다 한 바퀴")
    known = {}        # 구역 → 이미 알린 좌석 집합
    bad_rounds = 0
    first = True
    while True:
        found, errors = {}, 0
        for name, bid in BLOCKS.items():
            try:
                seats = free_seats(fetch(bid))
                if len(seats) >= NEED:
                    found[name] = seats
            except Exception as e:
                errors += 1
                print(f"[{now()}] {name}(blockId {bid}) 확인 실패: {e}")
            if not LOCAL_DIR:
                time.sleep(GAP)
        summary = ", ".join(f"{k} {len(v)}석" for k, v in found.items()) or "없음"
        print(f"[{now()}] 한 바퀴 완료 | 빈자리: {summary} | 실패 {errors}/{len(BLOCKS)}")

        if errors == len(BLOCKS):
            bad_rounds += 1
            if bad_rounds == 3:
                notify("멜론 알리미 오류",
                       "3번 연속 전 구역 조회 실패. 로그인(쿠키)이 필요하거나 접속이 막혔을 수 있어요.")
        else:
            bad_rounds = 0
            if first:
                notify("멜론 알리미 시작", f"F1~F19 확인 시작 (현재 빈자리: {summary})")
                first = False

        new_msgs = []
        for name, seats in found.items():
            new = set(seats) - known.get(name, set())
            if new:
                new_msgs.append(f"{name}: {', '.join(sorted(new)[:4])}" + (" 외" if len(new) > 4 else ""))
        known = {k: set(v) for k, v in found.items()}
        if new_msgs:
            notify("멜론 YOASOBI 빈자리 떴다!", "\n".join(new_msgs))

        if LOCAL_DIR:
            return
        time.sleep(ROUND_INTERVAL)


if __name__ == "__main__":
    main()
