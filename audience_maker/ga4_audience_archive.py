# ga4_audience_archive.py
# 2026-12-21  Jonghyun Park w/ Claude
"""
GA4 잠재고객을 ID 로 지정해 보관 처리한다. (Admin API v1alpha)

⚠ 보관한 잠재고객은 복구할 수 없다. 기본은 미리보기이고,
  --apply 뒤에 대상 개수를 직접 입력해야 실행된다. ID 는 ga4_audience_list.py 로 확인한다.

사용 예
  python ga4_audience_archive.py --id 111 222
  python ga4_audience_archive.py --id 111 222 --apply
"""
from __future__ import annotations

import argparse
import os
import sys

import google.auth
import requests
from google.auth.exceptions import DefaultCredentialsError
from google.auth.transport.requests import AuthorizedSession

# ════════ 사용자가 바꿔야 하는 부분 ════════
PROPERTY_ID = os.environ.get("GA4_PROPERTY_ID", "YOUR_PROPERTY_ID")  # 숫자로 된 속성 ID
TIMEOUT = 60

# ════════ 내부 사용 ════════
API = "https://analyticsadmin.googleapis.com/v1alpha"
AUTH_SCOPES = ["https://www.googleapis.com/auth/analytics.edit"]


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
    parser = argparse.ArgumentParser(description="GA4 잠재고객 보관 처리")
    parser.add_argument("--property", default=PROPERTY_ID, help="숫자로 된 GA4 속성 ID")
    parser.add_argument("--id", nargs="+", required=True, help="잠재고객 ID")
    parser.add_argument("--apply", action="store_true", help="실제로 보관 처리")
    args = parser.parse_args(argv)
    if not args.property.isdigit():
        raise SystemExit("[오류] GA4_PROPERTY_ID 를 숫자로 된 속성 ID 로 지정하세요")
    session = session or get_session()
    if session is None:
        raise SystemExit("[오류] 구글 인증을 찾지 못했습니다 (README 의 '인증' 참고)")
    found = {a["name"].split("/")[-1]: a for a in list_audiences(session, args.property)}
    ids = list(dict.fromkeys(args.id))
    unknown = [i for i in ids if i not in found]
    if unknown:
        raise SystemExit(f"[오류] 이 속성에 없는 ID 입니다: {', '.join(unknown)}")
    for i in ids:
        print(f"[보관 대상] {i}  {found[i].get('displayName', '')}")
    if not args.apply:
        print("미리보기입니다. 실제로 보관하려면 --apply 를 붙이세요")
        return 0
    if input(f"복구할 수 없습니다. 계속하려면 대상 개수({len(ids)})를 입력하세요: ").strip() != str(len(ids)):
        print("취소했습니다")
        return 1
    failed = 0
    for i in ids:
        try:
            check(session.post(f"{API}/properties/{args.property}/audiences/{i}:archive", json={}, timeout=TIMEOUT))
            print(f"  OK  {i}")
        except (RuntimeError, requests.RequestException) as e:
            failed += 1
            print(f"  FAIL  {i}  {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except RuntimeError as e:
        sys.exit(f"[오류] {e}")
