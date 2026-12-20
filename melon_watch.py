"""멜론티켓 좌석 알리미 (안드로이드 Termux용, 계속 실행)"""
import gzip
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

PROD_ID = os.environ.get("PROD_ID", "214279")
SCHEDULE_NO = os.environ.get("SCHEDULE_NO", "100001")
POC_CODE = os.environ.get("POC_CODE", "SC0002")
PERF_DATE = os.environ.get("PERF_DATE", "20270417")
COOKIE = os.environ.get("MELON_COOKIE", "")
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")
INTERVAL = int(os.environ.get("INTERVAL", "180"))
NEED = int(os.environ.get("NEED", "1"))

API_URL = "https://ticket.melon.com/tktapi/product/block/summary.json?v=1"

AREA_MIN = int(os.environ.get("AREA_MIN", "1"))
AREA_MAX = int(os.environ.get("AREA_MAX", "19"))


def in_target_area(s):
    """areaNo가 F1~F19 범위인지 확인 (areaName은 '구역' 고정이므로 areaNo 사용)"""
    area_no = str(s.get("areaNo", "")).strip().upper()
    m = re.match(r"^F(\d+)$", area_no)
    return bool(m) and AREA_MIN <= int(m.group(1)) <= AREA_MAX


def smart_decompress(raw_bytes, header_encoding=""):
    if raw_bytes[:2] == b"\x1f\x8b":
        return gzip.decompress(raw_bytes), "gzip(magic)"
    if raw_bytes[:1] == b"\x78":
        try:
            return zlib.decompress(raw_bytes), "zlib(magic)"
        except zlib.error:
            pass
    enc = (header_encoding or "").lower()
    if "gzip" in enc:
        return gzip.decompress(raw_bytes), "gzip(header)"
    if "deflate" in enc:
        try:
            return zlib.decompress(raw_bytes), "deflate(header)"
        except zlib.error:
            return zlib.decompress(raw_bytes, -zlib.MAX_WBITS), "raw-deflate(header)"
    return raw_bytes, "none"


def check_seats():
    body_dict = {
        "prodId": PROD_ID,
        "pocCode": POC_CODE,
        "scheduleNo": SCHEDULE_NO,
        "perfDate": PERF_DATE,
        "corpCodeNo": "",
    }
    body_bytes = urllib.parse.urlencode(body_dict).encode("utf-8")

    headers = {
        "Accept": "text/javascript, application/javascript, application/ecmascript, application/x-ecmascript, */*; q=0.01",
        "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept-Encoding": "gzip, deflate",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Cookie": COOKIE,
        "Origin": "https://ticket.melon.com",
        "Referer": "https://ticket.melon.com/reservation/popup/stepBlock.htm",
        "User-Agent": "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
        "X-Requested-With": "XMLHttpRequest",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
    }

    req = urllib.request.Request(API_URL, data=body_bytes, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw_bytes = resp.read()
            content_encoding = resp.headers.get("Content-Encoding", "")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"[HTTP 오류] {e.code} {e.reason}\n응답 내용: {detail}")

    raw_bytes, method = smart_decompress(raw_bytes, content_encoding)
    raw = raw_bytes.decode("utf-8", errors="replace")

    match = re.search(r"getBlockSummaryCountCallBack\((.+)\);?\s*$", raw.strip(), re.S)
    if match:
        raw = match.group(1).strip()

    data = json.loads(raw)
    code = str(data.get("code", ""))
    if code and code not in ("200", "0", "0000"):
        raise RuntimeError(
            f"[API 오류] code={code}, message={data.get('message', '')}\n"
            f"RAW: {json.dumps(data, ensure_ascii=False)[:500]}"
        )
    return data


def send_ntfy(msg):
    if not NTFY_TOPIC:
        print("NTFY_TOPIC 이 설정되지 않았습니다.")
        return
    try:
        req = urllib.request.Request(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=msg.encode("utf-8"),
            headers={
                "Content-Type": "text/plain; charset=utf-8",
                "User-Agent": "melon-watch/1.0",
            },
            method="POST",
        )
        urllib.request.urlopen(req, timeout=10)
        print(f"[알림 전송] {msg}")
    except Exception as e:
        print(f"ntfy 전송 실패: {e}")


def display_name(s):
    """알림/로그에 표시할 이름: areaNo + 좌석 등급"""
    area_no = str(s.get("areaNo", "")).strip()
    grade = str(s.get("seatGradeName", "")).strip()
    return f"{area_no} {grade}".strip()


def main():
    if not COOKIE:
        print("MELON_COOKIE 가 비어 있습니다.")
        return

    print(f"시작: PROD_ID={PROD_ID}, SCHEDULE_NO={SCHEDULE_NO}")
    print(f"주기={INTERVAL}초, ntfy topic={NTFY_TOPIC}")

    last_notified = set()
    first = True
    while True:
        try:
            data = check_seats()
            summary = data.get("summary", [])

            if first:
                targets = [s for s in summary if in_target_area(s)]
                print(f"전체 항목 수: {len(summary)}, 대상 구역 항목 수: {len(targets)}")
                for s in targets:
                    print(f"  [O] {display_name(s)} 잔여={s.get('realSeatCntlk')}")
                print("[O] 표시된 구역만 알림 대상입니다.")
                first = False

            hits = [
                s for s in summary
                if in_target_area(s) and int(s.get("realSeatCntlk", 0) or 0) >= NEED
            ]

            now = time.strftime("%H:%M:%S")
            if hits:
                lines = []
                current = set()
                for s in hits:
                    key = display_name(s)
                    cnt = s.get("realSeatCntlk", 0)
                    current.add(key)
                    lines.append(f"{key}: {cnt}석")

                if current - last_notified:
                    send_ntfy(f"[{now}] 멜론 좌석 발견!\n" + "\n".join(lines))
                last_notified = current
            else:
                print(f"[{now}] 빈 좌석 없음")
                last_notified = set()

            time.sleep(INTERVAL)

        except KeyboardInterrupt:
            print("\n중지됨.")
            break
        except Exception as e:
            print(f"오류: {e}")
            time.sleep(60)


if __name__ == "__main__":
    main()
