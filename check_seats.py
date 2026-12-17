"""메가박스 좌석 알리미 (GitHub Actions용)

좌석 목록을 받아서, 원하는 범위에 NEED개 이상 붙은 빈자리가 있으면 ntfy로 폰에 알림을 보낸다.
설정은 GitHub 저장소의 Secrets/Variables(환경변수)로 넣는다.
"""
import json
import os
import sys
import urllib.request

# ===== 설정 (환경변수로 바꿀 수 있음) =====
SEAT_API_URL = os.environ.get("SEAT_API_URL") or \
    "https://m.megabox.co.kr/on/oh/ohz/PcntSeatChoi/selectSeatList.do"
PLAY_SCHDL_NO = os.environ.get("PLAY_SCHDL_NO") or "2612190028001"   # 회차 번호 (GitHub 변수 PLAY_SCHDL_NO가 우선)
BRCH_NO = os.environ.get("BRCH_NO") or "0028"                        # 지점 번호 (대전신세계)
# Payload를 따로 알면 SEAT_API_BODY에 넣으면 그게 우선. 없으면 회차·지점 번호로 만든다.
SEAT_API_BODY = os.environ.get("SEAT_API_BODY") or \
    json.dumps({"playSchdlNo": PLAY_SCHDL_NO, "brchNo": BRCH_NO})
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")              # 폰에서 구독한 ntfy 토픽
ROWS = os.environ.get("ROWS", "FGHIJK")                    # 원하는 열
COL_MIN = int(os.environ.get("COL_MIN", "9"))              # 원하는 좌석 번호 범위
COL_MAX = int(os.environ.get("COL_MAX", "18"))
NEED = int(os.environ.get("NEED", "2"))                    # 연속으로 붙어 있어야 하는 좌석 수
LOCAL_JSON = os.environ.get("LOCAL_JSON", "")              # 테스트용: 저장된 응답 파일 경로

FREE_CODE = "GERN_SELL"  # 예매 가능한 좌석 상태 (판매된 좌석은 SCT04)


def fetch_seats():
    if LOCAL_JSON:
        with open(LOCAL_JSON, encoding="utf-8") as f:
            return json.load(f)
    # PC 주소와 모바일 주소를 번갈아 시도한다 (한쪽이 막혀도 다른 쪽으로)
    urls = [SEAT_API_URL] if os.environ.get("SEAT_API_URL") else [
        "https://www.megabox.co.kr/on/oh/ohz/PcntSeatChoi/selectSeatList.do",
        "https://m.megabox.co.kr/on/oh/ohz/PcntSeatChoi/selectSeatList.do",
    ]
    last_err = None
    for attempt in range(2):
        for url in urls:
            host = url.split("/")[2]
            req = urllib.request.Request(
                url,
                data=SEAT_API_BODY.encode("utf-8"),
                headers={
                    "Content-Type": ("application/json; charset=UTF-8"
                                     if SEAT_API_BODY.strip().startswith("{")
                                     else "application/x-www-form-urlencoded; charset=UTF-8"),
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                  "(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36",
                    "Origin": f"https://{host}",
                    "Referer": f"https://{host}/booking",
                    "X-Requested-With": "XMLHttpRequest",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=40) as r:
                    print(f"접속 성공: {host}")
                    return json.load(r)
            except Exception as e:  # 시간 초과, 차단 등
                last_err = e
                print(f"접속 실패 ({attempt + 1}회차) {host}: {e}")
    sys.exit(f"메가박스 서버에 접속하지 못했어요. 해외 서버 접속 차단일 수 있어요. 마지막 오류: {last_err}")


def find_good(data):
    free = {
        (s["rowNm"], s["seatNo"])
        for s in data.get("seatListSD01", [])
        if s.get("seatStatCd") == FREE_CODE and s.get("seatClassCd") == "GERN_CLS"
    }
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
    if not NTFY_TOPIC:
        print("NTFY_TOPIC이 없어 알림은 건너뜀")
        return
    body = json.dumps({
        "topic": NTFY_TOPIC, "title": title, "message": message,
        "priority": 5, "tags": ["rotating_light"],
    }).encode("utf-8")
    req = urllib.request.Request("https://ntfy.sh/", data=body,
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=20).read()


def main():
    data = fetch_seats()
    info = data.get("movieDtlInfo") or {}
    show = f"{info.get('movieNm', '')} {info.get('playDe', '')} {info.get('playStartTime', '')}".strip()
    hits, free_count = find_good(data)
    print(f"[{show}] 빈 좌석 {free_count}개 / 조건 맞는 자리: {', '.join(hits[:10]) or '없음'}")
    if free_count == 0 and not data.get("seatListSD01"):
        notify("좌석 알리미 오류", "좌석 목록을 못 받았어요. 요청 주소나 내용을 확인해 주세요.")
        sys.exit(1)
    if hits:
        notify("메가박스 좋은 자리 떴다!", f"{show}\n빈자리: {', '.join(hits[:6])}")


if __name__ == "__main__":
    main()
