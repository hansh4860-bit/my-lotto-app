import json
import os
import time
from typing import Dict, List, Optional
import requests
import urllib3

DATA_FILE = "lotto_history.json"
API_URL = "https://www.dhlottery.co.kr/common.do?method=getLottoNumber&drwNo={}"
REQUEST_DELAY_SEC = 0.1
SAVE_INTERVAL = 50
MAX_RETRIES = 3
VERIFY_SSL = True

if not VERIFY_SSL:
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def create_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
        "Referer": "https://www.dhlottery.co.kr/gameResult.do?method=byWin",
        "X-Requested-With": "XMLHttpRequest",
    })
    return session


def fetch_single_draw(session: requests.Session, drw_no: int) -> Optional[Dict]:
    url = API_URL.format(drw_no)
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            res = session.get(url, timeout=10, verify=VERIFY_SSL)
            res.raise_for_status()

            content_type = res.headers.get("Content-Type", "")
            text = res.text.strip()

            # HTML 응답 수신 시 무한 루프 대신 원인 즉시 출력 후 중단
            if "json" not in content_type.lower() and not text.startswith("{"):
                raise RuntimeError(
                    f"[응답 형식 오류] 제{drw_no}회에서 JSON 대신 HTML이 반환되었습니다.\n"
                    f"  - Content-Type: {content_type}\n"
                    f"  - 응답 앞부분:\n{text[:300]}"
                )

            data = json.loads(text)
            if data.get("returnValue") == "success":
                nums = sorted([
                    int(data["drwtNo1"]), int(data["drwtNo2"]), int(data["drwtNo3"]),
                    int(data["drwtNo4"]), int(data["drwtNo5"]), int(data["drwtNo6"]),
                ])
                return {
                    "drwNo": int(data["drwNo"]),
                    "date": data["drwNoDate"],
                    "numbers": nums,
                    "bonus": int(data["bnusNo"]),
                }

            print(f"  [알림] 제{drw_no}회 API 응답 returnValue={data.get('returnValue')}")
            return None

        except requests.exceptions.SSLError as e:
            raise RuntimeError(
                f"[SSL 오류] TLS 인증서 검증 실패. 개인망/핫스팟을 이용하거나 "
                f"VERIFY_SSL = False 설정 후 재시도하십시오.\n상세: {e}"
            )
        except RuntimeError:
            raise
        except Exception as e:
            if attempt == MAX_RETRIES:
                print(f"  [경고] 제{drw_no}회 조회 실패 (건너뜀): {e}")
                return None
            time.sleep(0.5 * attempt)
    return None


def load_existing_data(filepath: str) -> Dict[int, Dict]:
    if not os.path.exists(filepath):
        return {}
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            raw_list = json.load(f)
            return {int(item["drwNo"]): item for item in raw_list}
    except Exception:
        return {}


def save_data(filepath: str, data_map: Dict[int, Dict]) -> None:
    sorted_list = [data_map[k] for k in sorted(data_map.keys())]
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(sorted_list, f, ensure_ascii=False, indent=2)


def find_latest_round(session: requests.Session, start_guess: int) -> int:
    curr = max(1, start_guess)
    while fetch_single_draw(session, curr + 1) is not None:
        curr += 1
        time.sleep(REQUEST_DELAY_SEC)
    while curr > 1 and fetch_single_draw(session, curr) is None:
        curr -= 1
        time.sleep(REQUEST_DELAY_SEC)
    return curr


def collect_all_history() -> List[Dict]:
    data_map = load_existing_data(DATA_FILE)
    existing_max = max(data_map.keys()) if data_map else 0

    session = create_session()
    try:
        session.get("https://www.dhlottery.co.kr/gameResult.do?method=byWin", timeout=10, verify=VERIFY_SSL)
    except Exception as e:
        print(f"[참고] 세션 쿠키 선방문 경고: {e}")

    print("최신 추첨 회차를 확인 중입니다...")
    guess = existing_max if existing_max > 0 else 1250
    latest_round = find_latest_round(session, guess)
    print(f"확인된 최신 회차: 제{latest_round}회 (기존 보유: {len(data_map)}회차)")

    missing_rounds = [r for r in range(1, latest_round + 1) if r not in data_map]
    if not missing_rounds:
        print("모든 회차가 이미 최신 상태로 동기화되어 있습니다.")
        return [data_map[k] for k in sorted(data_map.keys())]

    print(f"누락된 {len(missing_rounds)}개 회차 수집을 시작합니다...")
    for idx, r in enumerate(missing_rounds, start=1):
        info = fetch_single_draw(session, r)
        if info:
            data_map[r] = info
        if idx % SAVE_INTERVAL == 0 or idx == len(missing_rounds):
            save_data(DATA_FILE, data_map)
            print(f"  -> 진행률: {idx}/{len(missing_rounds)} (누적 저장: {len(data_map)}회차)")
        time.sleep(REQUEST_DELAY_SEC)

    print(f"수집 완료! '{DATA_FILE}' 파일이 업데이트되었습니다.\n")
    return [data_map[k] for k in sorted(data_map.keys())]


if __name__ == "__main__":
    try:
        collect_all_history()
    except RuntimeError as err:
        print(err)
