# ga4_property_setup.py
# 2026-12-21  Jonghyun Park w/ Claude
"""
CSV 한 장으로 GA4 맞춤 측정기준, 맞춤 측정항목, 주요 이벤트를 등록한다. (Admin API v1beta)

기본은 미리보기. --apply 를 붙이고 y 를 입력해야 등록한다.
이미 있는 항목은 수정하지 않고, 설정이 CSV 와 다르면 표시만 한다.

사용 예
  python ga4_property_setup.py
  python ga4_property_setup.py --apply
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import google.auth
import requests
from google.auth.exceptions import DefaultCredentialsError
from google.auth.transport.requests import AuthorizedSession

# ════════ 사용자가 바꿔야 하는 부분 ════════
PROPERTY_ID = os.environ.get("GA4_PROPERTY_ID", "YOUR_PROPERTY_ID")  # 숫자로 된 속성 ID
INPUT_CSV = Path(__file__).resolve().parent / "property_setup_input.csv"
OUTPUT_DIR = Path(__file__).resolve().parent / "output"
TIMEOUT = 60

# ════════ 내부 사용 ════════
API = "https://analyticsadmin.googleapis.com/v1beta"
AUTH_SCOPES = ["https://www.googleapis.com/auth/analytics.edit"]
# type → (API 경로이자 응답 키, 고유 이름 필드, CSV 와 비교할 필드)
KINDS = {
    "custom_dimension": ("customDimensions", "parameterName", ("displayName", "scope")),
    "custom_metric": ("customMetrics", "parameterName", ("displayName", "scope", "measurementUnit")),
    "key_event": ("keyEvents", "eventName", ("countingMethod",)),
}
DIMENSION_SCOPES = {"EVENT", "USER", "ITEM"}
UNITS = {"STANDARD", "CURRENCY", "FEET", "METERS", "KILOMETERS", "MILES", "MILLISECONDS", "SECONDS", "MINUTES", "HOURS"}
COUNTING = {"ONCE_PER_EVENT", "ONCE_PER_SESSION"}
REQUIRED_COLUMNS = {"type", "name", "display_name", "scope"}


def build(row: dict) -> tuple[str, dict]:
    kind, name = row["type"].lower(), row["name"]
    if kind not in KINDS:
        raise ValueError(f"type 은 {', '.join(KINDS)} 중 하나입니다 ({kind})")
    if not re.fullmatch(r"[^\W\d_]\w*", name):
        raise ValueError(f"name 은 글자로 시작하고 글자, 숫자, _ 만 쓸 수 있습니다 ({name!r})")
    if kind == "key_event":
        counting = (row.get("counting_method") or "ONCE_PER_EVENT").upper()
        if counting not in COUNTING:
            raise ValueError(f"counting_method 는 {', '.join(sorted(COUNTING))} 중 하나입니다 ({counting})")
        return kind, {"eventName": name, "countingMethod": counting}
    display, description = row["display_name"] or name, row.get("description", "")
    if len(display) > 82 or len(description) > 150:
        raise ValueError("display_name 은 82자, description 은 150자까지입니다")
    if not re.fullmatch(r"[^\W\d_][\w ]*", display):
        raise ValueError(f"display_name 은 글자로 시작하고 글자, 숫자, 공백, _ 만 쓸 수 있습니다 ({display!r})")
    scope = (row["scope"] or "EVENT").upper()
    body = {"parameterName": name, "displayName": display, "scope": scope}
    if description:
        body["description"] = description
    if kind == "custom_dimension":
        if scope not in DIMENSION_SCOPES:
            raise ValueError(f"scope 는 EVENT, USER, ITEM 중 하나입니다 ({scope})")
        return kind, body
    unit = (row.get("measurement_unit") or "STANDARD").upper()
    if scope != "EVENT" or unit not in UNITS:
        raise ValueError(f"custom_metric 은 scope=EVENT, 단위는 {', '.join(sorted(UNITS))} 중 하나입니다")
    body["measurementUnit"] = unit
    if unit == "CURRENCY":
        restricted = (row.get("restricted_type") or "").upper()
        if restricted not in ("COST_DATA", "REVENUE_DATA"):
            raise ValueError("CURRENCY 단위는 restricted_type 에 COST_DATA 또는 REVENUE_DATA 가 필요합니다")
        body["restrictedMetricType"] = [restricted]
    return kind, body


def identity(kind: str, item: dict) -> tuple:
    # 같은 파라미터라도 scope 가 다르면 별개의 맞춤 측정기준이다
    return (kind, item.get(KINDS[kind][1]), item.get("scope") if kind != "key_event" else None)


def read_items(path: Path) -> list[tuple[str, dict]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise SystemExit(f"[오류] {path.name} 에 컬럼이 없습니다: {', '.join(sorted(missing))}")
        rows = [(i, {k: (v or "").strip() for k, v in r.items() if k}) for i, r in enumerate(reader, 2)]
    items, errors, seen = [], [], set()
    for line, row in rows:
        if not any(row.values()):
            continue
        try:
            kind, body = build(row)
            if identity(kind, body) in seen:
                raise ValueError("같은 항목이 또 있습니다")
            seen.add(identity(kind, body))
            items.append((kind, body))
        except ValueError as e:
            errors.append(f"{line}행: {e}")
    if errors:
        raise SystemExit("[오류] 입력 CSV 를 고쳐 주세요\n  - " + "\n  - ".join(errors))
    if not items:
        raise SystemExit(f"[오류] {path.name} 에 항목이 없습니다")
    return items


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


def list_items(session, property_id: str, kind: str) -> list[dict]:
    resource = KINDS[kind][0]
    found, token = [], ""
    while True:
        params = {"pageSize": 200, **({"pageToken": token} if token else {})}
        data = check(session.get(f"{API}/properties/{property_id}/{resource}", params=params, timeout=TIMEOUT))
        found += data.get(resource, [])
        token = data.get("nextPageToken", "")
        if not token:
            return found


def main(argv=None, session=None) -> int:
    parser = argparse.ArgumentParser(description="GA4 맞춤 측정기준, 측정항목, 주요 이벤트 일괄 등록")
    parser.add_argument("--input", type=Path, default=INPUT_CSV)
    parser.add_argument("--property", default=PROPERTY_ID, help="숫자로 된 GA4 속성 ID")
    parser.add_argument("--apply", action="store_true", help="실제로 등록")
    parser.add_argument("--yes", action="store_true", help="--apply 의 y/N 확인 생략")
    args = parser.parse_args(argv)
    if not args.input.exists():
        raise SystemExit(f"[오류] 입력 파일이 없습니다: {args.input}\n  property_setup_input_example.csv 를 복사해 만드세요")
    items = read_items(args.input)
    ready = args.property.isdigit()
    session = session or (get_session() if ready else None)
    if args.apply and not ready:
        raise SystemExit("[오류] GA4_PROPERTY_ID 를 숫자로 된 속성 ID 로 지정하세요")
    if args.apply and session is None:
        raise SystemExit("[오류] 구글 인증을 찾지 못했습니다 (README 의 '인증' 참고)")

    existing = {}
    if session:
        for kind in dict.fromkeys(k for k, _ in items):
            existing.update({identity(kind, x): x for x in list_items(session, args.property, kind)})
    else:
        print("※ 속성 ID 나 인증이 없어 기존 설정과는 비교하지 않았습니다 (CSV 검증만)\n")
    todo = []
    for kind, body in items:
        old = existing.get(identity(kind, body))
        label = body[KINDS[kind][1]]
        if old is None:
            todo.append((kind, body))
            print(f"[등록] {kind}  {label}")
        else:
            changed = [f"{k}: {old.get(k)} ≠ {body[k]}" for k in KINDS[kind][2] if old.get(k) != body.get(k)]
            print(f"[이미 있음] {kind}  {label}" + (f"  (다름: {', '.join(changed)})" if changed else ""))
    print(f"\n등록 {len(todo)}개 / 건너뜀 {len(items) - len(todo)}개")
    if not args.apply:
        print("미리보기입니다. 실제로 등록하려면 --apply 를 붙이세요")
        return 0
    if not todo:
        return 0
    if not args.yes and input(f"속성 {args.property} 에 {len(todo)}개를 등록할까요? [y/N] ").strip().lower() != "y":
        print("취소했습니다")
        return 1
    results = []
    for kind, body in todo:
        # 등록은 자동 재시도하지 않는다
        try:
            made = check(session.post(f"{API}/properties/{args.property}/{KINDS[kind][0]}", json=body, timeout=TIMEOUT))
            result = ["OK", made.get("name", "")]
        except requests.RequestException as e:
            result = ["UNKNOWN", f"응답 없음, 다시 미리보기로 확인 필요: {type(e).__name__}"]
        except RuntimeError as e:
            result = ["FAIL", str(e)]
        results.append([kind, body[KINDS[kind][1]], *result])
        print("  " + "  ".join(results[-1]))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"property_setup_{datetime.now():%y%m%d_%H%M%S}.csv"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["type", "name", "status", "message"])
        writer.writerows(results)
    failed = sum(r[2] != "OK" for r in results)
    print(f"\n성공 {len(results) - failed}개 / 실패 {failed}개 → {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except RuntimeError as e:
        sys.exit(f"[오류] {e}")
