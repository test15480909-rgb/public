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
    name = f"{s.get('floorName', '')} {s.get('areaName', '')}"
    m = re.search(r"F\s*(\d+)", name, re.I)
    return bool(m) and AREA_MIN <= int(m.group(1)) <= AREA_MAX


def smart_decompress(raw_bytes, header_encoding=""):
    """압축 해제: 매직 바이트 우선, 그 다음 헤더, 마지막으로 Brotli 강제 시도"""
    # 1. gzip 매직
    if raw_bytes[:2] == b"\x1f\x8b":
        return gzip.decompress(raw_bytes), "gzip(magic)"

    # 2. zlib/deflate 매직
    if raw_bytes[:1] == b"\x78":
        try:
            return zlib.decompress(raw_bytes), "zlib(magic)"
        except zlib.error:
            pass

    # 3. 헤더 기반
    enc = (header_encoding or "").lower()
    if "gzip" in enc:
        return gzip.decompress(raw_bytes), "gzip(header)"
    if "deflate" in enc:
        try:
            return zlib.decompress(raw_bytes), "deflate(header)"
        except zlib.error:
            return zlib.decompress(raw_bytes, -zlib.MAX_WBITS), "raw-deflate(header)"

    # 4. Brotli 강제 시도 (매직 바이트가 없고 헤더도 없을 때)
    try:
        import brotli
        return brotli.decompress(raw_bytes), "br(forced)"
    except ImportError:
        raise RuntimeError("Brotli 응답으로 보입니다. 'pip install brotli' 후 재시도하세요.")
    except Exception:
        pass

    # 5. 압축되지 않은 것으로 간주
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
        "Accept-Encoding": "gzip, deflate, br",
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

    print(f"[디버그] Content-Encoding='{content_encoding}', 첫 8바이트={raw_bytes[:8].hex()}")

    try:
        raw_bytes, method = smart_decompress(raw_bytes, content_encoding)
        print(f"[디버그] 압축 해제 방식: {method}, 해제 후 길이={len(raw_bytes)}")
    except Exception as e:
        raise RuntimeError(f"[압축 해제 실패] Content-Encoding={content_encoding}, 오류={e}")

    raw = raw_bytes.decode("utf-8", errors="replace")

    match = re.search(r"getBlockSummaryCountCallBack\((.+)\);?\s*$", raw.strip(), re.S)
    if match:
        raw = match.group(1).strip()

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        raise RuntimeError(f"[JSON 아님] 응답 앞부분: {raw[:300]}")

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
                print(f"응답 키: {list(data.keys())}")
                print(f"전체 구역 수: {len(summary)}")
                for s in summary:
                    mark = "O" if in_target_area(s) else "-"
                    print(f"  [{mark}] {s.get('floorName','')} {s.get('areaName','')} "
                          f"잔여={s.get('realSeatCntlk')}")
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
                    key = f"{s.get('floorName', '')} {s.get('areaName', '')}".strip()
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
