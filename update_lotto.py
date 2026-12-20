import json
import os
import requests

DATA_FILE = "lotto_history.json"
API_URL = "https://www.dhlottery.co.kr/common.do?method=getLottoNumber&drwNo={}"

def load_history():
    if not os.path.exists(DATA_FILE):
        return []
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def fetch_draw(drw_no):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36",
        "Referer": "https://www.dhlottery.co.kr/",
    }
    try:
        r = requests.get(API_URL.format(drw_no), headers=headers, timeout=10)
        if "json" not in r.headers.get("Content-Type", "").lower():
            return None
        data = r.json()
        if data.get("returnValue") == "success":
            return {
                "drwNo": int(data["drwNo"]),
                "date": data.get("drwNoDate", ""),
                "numbers": sorted([
                    int(data["drwtNo1"]), int(data["drwtNo2"]), int(data["drwtNo3"]),
                    int(data["drwtNo4"]), int(data["drwtNo5"]), int(data["drwtNo6"]),
                ]),
                "bonus": int(data["bnusNo"]),
            }
    except Exception as e:
        print(f"제{drw_no}회 조회 오류: {e}")
    return None

def main():
    history = load_history()
    last_no = max([h["drwNo"] for h in history]) if history else 1255
    updated = False

    next_no = last_no + 1
    while True:
        draw = fetch_draw(next_no)
        if not draw:
            break
        history.append(draw)
        print(f"✅ 제{next_no}회 추가 완료: {draw['numbers']} + {draw['bonus']}")
        updated = True
        next_no += 1

    if updated:
        history.sort(key=lambda x: x["drwNo"])
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
    else:
        print("신규 업데이트할 회차가 없습니다.")

if __name__ == "__main__":
    main()
