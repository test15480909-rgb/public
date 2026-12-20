"""멜론티켓 좌석 알리미 (안드로이드 Termux용, 계속 실행)

YOASOBI 고양 2027-04-17 19:30 회차의 플로어 F1~F19 구역을 확인하고,
선택 가능한 좌석이 새로 생기면 ntfy로 폰에 알림을 보낸다. 예매는 직접 한다.

실행 예:
  export MELON_COOKIE='브라우저에서_복사한_전체_Cookie'
  export POC_CODE="WP15"
  export NTFY_TOPIC=mega
  python melon_watch.py
"""
import json
import os
import time
import urllib.parse
import urllib.request

# ===== 설정 (환경변수로 바꿀 수 있음) =====
PROD_ID = os.environ.get("PROD_ID", "214279")          # 공연 번호
SCHEDULE_NO = os.environ.get("SCHEDULE_NO", "100001")  # 회차 (2027-04-17 19:30)
POC_CODE = os.environ.get("POC_CODE", "WP15")          # 예매 팝업에서 확인한 값
COOKIE = os.environ.get("MELON_COOKIE", "")            # 필수: 브라우저에서 복사
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")          # ntfy 토픽
INTERVAL = int(os.environ.get("INTERVAL", "180"))      # 확인 간격(초)
NEED = int(os.environ.get("NEED", "1"))                # 필요한 최소 빈 좌석 수

API_URL = "https://ticket.melon.com/tktapi/product/block/summary.json?v=1"


# ===== 요청 헤더 =====
def build_headers():
    return {
        'Accept': 'text/javascript, application/javascript, */*; q=0.01',
        'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
        'Cookie': COOKIE,
        'Host': 'ticket.melon.com',
        'Referer': 'https://ticket.melon.com/reservation/popup/stepBlock.htm',
        'User-Agent': 'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36',
    }


# ===== 좌석 현황 조회 =====
def check_seats():
    """전체 구역의 좌석 현황을 한 번에 가져온다."""
    # 9990 오류 해결: perfDate, seatGradeNo, corpCodeNo 필드를 비어 있어도 반드시 포함
    body = urllib.parse.urlencode({
        "prodId": PROD_ID,
        "pocCode": POC_CODE,
        "scheduleNo": SCHEDULE_NO,
        "perfDate": "",
        "seatGradeNo": "",
        "corpCodeNo": "",
    }).encode("utf-8")

    req = urllib.request.Request(
        API_URL,
        data=body,
        headers=build_headers(),
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read().decode("utf-8")

    data = json.loads(raw)

    # 서버가 오류 코드를 반환한 경우 명확히 출력
    code = str(data.get("code", ""))
    if code and code not in ("200", "0"):
        msg = data.get("message", "")
        raise RuntimeError(f"API 오류 code={code}, message={msg} / raw={raw[:200]}")

    return data


# ===== ntfy 알림 =====
def send_ntfy(msg):
    """ntfy로 폰에 푸시 알림을 보낸다."""
    if not NTFY_TOPIC:
        print("NTFY_TOPIC이 설정되지 않아 알림을 보내지 않습니다.")
        return
    try:
        urllib.request.urlopen(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=msg.encode("utf-8"),
            timeout=10,
        )
        print(f"[알림 전송] {msg}")
    except Exception as e:
        print(f"알림 전송 실패: {e}")


# ===== 메인 루프 =====
def main():
    if not COOKIE:
        print("오류: MELON_COOKIE 환경변수가 비어 있습니다.")
        print('  export MELON_COOKIE="브라우저에서_복사한_Cookie"')
        return

    print(f"멜론 좌석 알리미 시작: PROD_ID={PROD_ID}, SCHEDULE_NO={SCHEDULE_NO}")
    print(f"{INTERVAL}초마다 전체 구역 확인 / ntfy 토픽={NTFY_TOPIC}")

    last_notified = set()  # 이미 알린 구역 기록 (중복 알림 방지)

    while True:
        try:
            data = check_seats()
            summary = data.get("summary", [])

            hits = [
                s for s in summary
                if int(s.get("realSeatCntlk", 0)) >= NEED
            ]

            if hits:
                lines = []
                current = set()
                for s in hits:
                    floor_name = s.get("floorName", "")
                    area_name = s.get("areaName", "")
                    cnt = s.get("realSeatCntlk", 0)
                    key = f"{floor_name} {area_name}"
                    current.add(key)
                    lines.append(f"{key}: {cnt}석")

                new_keys = current - last_notified
                if new_keys:
                    now = time.strftime("%H:%M:%S")
                    msg = f"[{now}] 멜론 빈자리!\n" + "\n".join(lines)
                    send_ntfy(msg)
                last_notified = current
            else:
                last_notified = set()

            time.sleep(INTERVAL)

        except KeyboardInterrupt:
            print("\n중지합니다.")
            break
        except Exception as e:
            print(f"오류: {e}")
            time.sleep(30)


if __name__ == "__main__":
    main()
