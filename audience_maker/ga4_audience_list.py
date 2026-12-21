# ga4_audience_list.py
# 2026-12-21  Jonghyun Park w/ Claude
"""
GA4 속성의 잠재고객 목록을 CSV 로 저장한다. (Admin API v1alpha, 읽기 전용)

사용 예
  python ga4_audience_list.py
  python ga4_audience_list.py --search cart         # 이름 부분 일치
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import google.auth
import requests
from google.auth.exceptions import DefaultCredentialsError
from google.auth.transport.requests import AuthorizedSession

# ════════ 사용자가 바꿔야 하는 부분 ════════
PROPERTY_ID = os.environ.get("GA4_PROPERTY_ID", "YOUR_PROPERTY_ID")  # 숫자로 된 속성 ID
OUTPUT_DIR = Path(__file__).resolve().parent / "output"
TIMEOUT = 60

# ════════ 내부 사용 ════════
API = "https://analyticsadmin.googleapis.com/v1alpha"
AUTH_SCOPES = ["https://www.googleapis.com/auth/analytics.readonly"]


def get_session() -> AuthorizedSession | None:
    try:
        credentials, _ = google.auth.default(scopes=AUTH_SCOPES)
    except DefaultCredentialsError:
        return None
    return AuthorizedSession(credentials)


def check(response: requests.Response) -> dict:
    if response.ok:
        return response.json()
    try:
        message = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        message = response.text[:300]
    raise RuntimeError(f"HTTP {response.status_code}: {message}")


def list_audiences(session, property_id: str) -> list[dict]:
    found, token = [], ""
    while True:
        params = {"pageSize": 200, **({"pageToken": token} if token else {})}
        data = check(session.get(f"{API}/properties/{property_id}/audiences", params=params, timeout=TIMEOUT))
        found += data.get("audiences", [])
        token = data.get("nextPageToken", "")
        if not token:
            return found


def main(argv=None, session=None) -> int:
    parser = argparse.ArgumentParser(description="GA4 잠재고객 목록")
    parser.add_argument("--property", default=PROPERTY_ID, help="숫자로 된 GA4 속성 ID")
    parser.add_argument("--search", default="", help="이름 부분 일치")
    args = parser.parse_args(argv)
    if not args.property.isdigit():
        raise SystemExit("[오류] GA4_PROPERTY_ID 를 숫자로 된 속성 ID 로 지정하세요")
    session = session or get_session()
    if session is None:
        raise SystemExit("[오류] 구글 인증을 찾지 못했습니다 (README 의 '인증' 참고)")
    rows = [
        {
            "audience_id": a["name"].split("/")[-1],
            "audience_name": a.get("displayName", ""),
            "description": a.get("description", ""),
            "duration_days": a.get("membershipDurationDays", ""),
            "created": a.get("createTime", ""),
            "definition": json.dumps(a.get("filterClauses", []), ensure_ascii=False),
        }
        for a in list_audiences(session, args.property)
        if args.search.lower() in a.get("displayName", "").lower()
    ]
    for r in rows:
        print(f"{r['audience_id']}  {r['audience_name']}")
    print(f"\n{len(rows)}개")
    if rows:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        path = OUTPUT_DIR / f"audience_list_{datetime.now():%y%m%d_%H%M%S}.csv"
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(f"→ {path}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except RuntimeError as e:
        sys.exit(f"[오류] {e}")
