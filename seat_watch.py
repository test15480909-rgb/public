"""메가박스 좌석 알리미 (안드로이드 Termux용, 계속 실행)

일정 간격으로 좌석을 확인하고, 원하는 범위에 빈자리가 새로 생기면 ntfy로 폰에 알림을 보낸다.
상영 시작 시간이 지나면 자동으로 멈춘다.

실행 예:
  NTFY_TOPIC=내토픽 python seat_watch.py
"""
import datetime
import json
import os
import time
import urllib.request

# ===== 설정 (환경변수로 바꿀 수 있음) =====
PLAY_SCHDL_NO = os.environ.get("PLAY_SCHDL_NO", "2612250028062")  # 12/25 13:10 대전 돌비 듄: 파트 3
BRCH_NO = os.environ.get("BRCH_NO", "0028")                       # 대전신세계
ROWS = os.environ.get("ROWS", "HIJKLM")                           # 원하는 열
COL_MIN = int(os.environ.get("COL_MIN", "8"))                     # 원하는 좌석 번호 범위
COL_MAX = int(os.environ.get("COL_MAX", "19"))
NEED = int(os.environ.get("NEED", "2"))                           # 붙어 있어야 하는 좌석 수
INTERVAL = int(os.environ.get("INTERVAL", "90"))                  # 확인 간격(초)
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")                     # 폰에서 구독한 ntfy 토픽
# ======================================

URL = "https://www.megabox.co.kr/on/oh/ohz/PcntSeatChoi/selectSeatList.do"
FREE_CODE = "GERN_SELL"   # 예매 가능 (판매된 좌석은 SCT04)
KST = datetime.timezone(datetime.timedelta(hours=9))


def now():
    return datetime.datetime.now(KST).strftime("%H:%M:%S")


def fetch():
    body = json.dumps({"playSchdlNo": PLAY_SCHDL_NO, "brchNo": BRCH_NO}).encode()
    req = urllib.request.Request(URL, data=body, method="POST", headers={
        "Content-Type": "application/json; charset=UTF-8",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36",
        "Origin": "https://www.megabox.co.kr",
        "Referer": "https://www.megabox.co.kr/booking",
        "X-Requested-With": "XMLHttpRequest",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def find_good(data):
    free = {(s["rowNm"], s["seatNo"]) for s in data.get("seatListSD01", [])
            if s.get("seatStatCd") == FREE_CODE and s.get("seatClassCd") == "GERN_CLS"}
    hits = []
    for row in ROWS:
        run = []
        for col in range(COL_MIN, COL_MAX + 1):
            if (row, col) in free:
                run.append(f"{row}{col}")
                if len(run) >= NEED:
                    hits.append("+".join(run[-NEED:]))
            else:
                run = []
    return hits, len(free)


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


def show_start(info):
    try:
        return datetime.datetime.strptime(
            info["playDe"] + info["playStartTime"], "%Y%m%d%H%M").replace(tzinfo=KST)
    except Exception:
        return None


def main():
    if not NTFY_TOPIC:
        print("⚠️ NTFY_TOPIC이 없어서 폰 알림 없이 화면에만 표시해요.")
    print(f"좌석 알리미 시작: {ROWS}열 {COL_MIN}~{COL_MAX}번, {NEED}자리 연속, {INTERVAL}초 간격")
    last_hits = set()
    fails = 0
    first = True
    while True:
        try:
            data = fetch()
            fails = 0
            info = data.get("movieDtlInfo") or {}
            show = f"{info.get('movieNm', '')} {info.get('playDe', '')} {info.get('playStartTime', '')}".strip()
            start = show_start(info)
            if start and datetime.datetime.now(KST) >= start:
                notify("좌석 알리미 종료", f"{show} 상영이 시작돼서 멈췄어요.")
                return
            hits, free_count = find_good(data)
            print(f"[{now()}] {show} | 빈 좌석 {free_count}개 | 조건 맞는 자리: {', '.join(hits[:6]) or '없음'}")
            if first:
                notify("좌석 알리미 시작", f"{show} 확인 시작 (현재 조건 맞는 자리: {', '.join(hits[:6]) or '없음'})")
                first = False
            new = set(hits) - last_hits
            if new:
                notify("메가박스 좋은 자리 떴다!", f"{show}\n빈자리: {', '.join(sorted(new)[:6])}")
            last_hits = set(hits)
        except Exception as e:
            fails += 1
            print(f"[{now()}] 확인 실패 ({fails}회 연속): {e}")
            if fails == 5:
                notify("좌석 알리미 오류", f"메가박스 접속이 5번 연속 실패했어요: {e}")
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
