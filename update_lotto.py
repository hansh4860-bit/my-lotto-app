import json
import os
import re
import time
from typing import Dict, List, Optional
import requests
import urllib3

DATA_FILE = "lotto_history.json"
API_URL = "https://www.dhlottery.co.kr/common.do?method=getLottoNumber&drwNo={}"
WEB_URL = "https://www.dhlottery.co.kr/gameResult.do?method=byWin&drwNo={}"
REQUEST_DELAY_SEC = 0.2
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
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json,*/*;q=0.8",
        "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
        "Referer": "https://www.dhlottery.co.kr/gameResult.do?method=byWin",
    })
    return session


def fetch_via_api(session: requests.Session, drw_no: int) -> Optional[Dict]:
    """1차 시도: 동행복권 공식 JSON API 호출"""
    url = API_URL.format(drw_no)
    try:
        res = session.get(url, timeout=10, verify=VERIFY_SSL)
        res.raise_for_status()
        text = res.text.strip()
        if not text.startswith("{"):
            print(f"  [API 스킵] 제{drw_no}회: JSON이 아닌 HTML 응답 반환 (해외 IP 차단 가능성)")
            return None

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
        print(f"  [API 알림] 제{drw_no}회: returnValue={data.get('returnValue')}")
        return None
    except Exception as e:
        print(f"  [API 경고] 제{drw_no}회 실패: {e}")
        return None


def fetch_via_web_html(session: requests.Session, drw_no: int) -> Optional[Dict]:
    """2차 시도: 동행복권 당첨결과 웹페이지 HTML에서 직접 정규식 파싱 (BeautifulSoup 불필요)"""
    url = WEB_URL.format(drw_no)
    try:
        res = session.get(url, timeout=10, verify=VERIFY_SSL)
        res.raise_for_status()
        html = res.text

        # 해당 회차 번호가 페이지 제목/본문에 실제로 존재하는지 검증
        round_match = re.search(r"<strong>(\d+)회</strong>", html)
        if not round_match or int(round_match.group(1)) != drw_no:
            return None

        # 추첨일 추출: (2026년 12월 26일 추첨)
        date_match = re.search(r"\((\d{4})년\s*(\d{2})월\s*(\d{2})일\s*추첨\)", html)
        if date_match:
            draw_date = f"{date_match.group(1)}-{date_match.group(2)}-{date_match.group(3)}"
        else:
            draw_date = ""

        # 당첨번호 6개 + 보너스번호 1개 추출
        win_block = re.search(r'class="num win"(.*?)</div>', html, re.DOTALL)
        bonus_block = re.search(r'class="num bonus"(.*?)</div>', html, re.DOTALL)
        if not win_block or not bonus_block:
            return None

        win_nums = [int(n) for n in re.findall(r'ball_645[^>]*>(\d+)</span>', win_block.group(1))]
        bonus_nums = [int(n) for n in re.findall(r'ball_645[^>]*>(\d+)</span>', bonus_block.group(1))]

        if len(win_nums) == 6 and len(bonus_nums) == 1:
            return {
                "drwNo": drw_no,
                "date": draw_date,
                "numbers": sorted(win_nums),
                "bonus": bonus_nums[0],
            }
        return None
    except Exception as e:
        print(f"  [WEB 경고] 제{drw_no}회 HTML 파싱 실패: {e}")
        return None


def fetch_single_draw(session: requests.Session, drw_no: int) -> Optional[Dict]:
    for attempt in range(1, MAX_RETRIES + 1):
        # 1차: JSON API
        result = fetch_via_api(session, drw_no)
        if result:
            return result

        # 2차: 웹페이지 HTML 직접 파싱
        result = fetch_via_web_html(session, drw_no)
        if result:
            print(f"  [WEB 성공] 제{drw_no}회 HTML 파싱으로 수집 완료")
            return result

        if attempt < MAX_RETRIES:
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
    return curr


def collect_all_history() -> List[Dict]:
    data_map = load_existing_data(DATA_FILE)
    existing_max = max(data_map.keys()) if data_map else 0

    session = create_session()
    try:
        session.get("https://www.dhlottery.co.kr/gameResult.do?method=byWin", timeout=10, verify=VERIFY_SSL)
    except Exception as e:
        print(f"[참고] 세션 쿠키 선방문 경고: {e}")

    print(f"최신 추첨 회차를 확인 중입니다... (기존 보유 최대: 제{existing_max}회)")
    guess = existing_max if existing_max > 0 else 1256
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
    collect_all_history()
