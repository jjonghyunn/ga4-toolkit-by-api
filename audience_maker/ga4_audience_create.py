# ga4_audience_create.py
# 2026-12-21  Jonghyun Park w/ Claude
"""
CSV 한 장으로 GA4 잠재고객(Audience)을 일괄 생성한다. (Admin API v1alpha)

기본은 미리보기(dry-run). --apply 를 붙이고 y 를 입력해야 실제로 만든다.
같은 이름의 잠재고객이 이미 있으면 만들지 않는다. 조건은 생성 후 바꿀 수 없으므로(API 가 Immutable)
조건이 다르면 표시만 하고 건너뛴다.

사용 예
  python ga4_audience_create.py                     # 미리보기 (인증이 없어도 CSV 검증과 요청 내용 확인 가능)
  python ga4_audience_create.py --show-payload      # 보낼 JSON 까지 출력
  python ga4_audience_create.py --apply             # 확인 후 생성
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import google.auth
import requests
from google.auth.exceptions import DefaultCredentialsError
from google.auth.transport.requests import AuthorizedSession

# ════════════════════════════════════════════════════════════════════
# 사용자가 바꿔야 하는 부분
# ════════════════════════════════════════════════════════════════════

# ─── 대상 속성 ───  숫자로 된 속성 ID (측정 ID G-XXXX 아님)
PROPERTY_ID = os.environ.get("GA4_PROPERTY_ID", "YOUR_PROPERTY_ID")

# ─── 입력 / 출력 ───
INPUT_CSV = Path(__file__).resolve().parent / "audiences_input.csv"
OUTPUT_DIR = Path(__file__).resolve().parent / "output"

# ─── 기본값 ───
DEFAULT_DURATION_DAYS = 30
DEFAULT_SCOPE = "USER"

# ─── 한도 ───
MAX_AUDIENCES = 100      # 일반 속성 기준 (360 은 400)
MAX_CONDITIONS = 10      # 잠재고객 하나당 조건 수
MAX_VALUE_LENGTH = 500   # 조건 값 하나의 글자 수
TIMEOUT = 60

# ════════════════════════════════════════════════════════════════════
# 내부 사용
# ════════════════════════════════════════════════════════════════════
API = "https://analyticsadmin.googleapis.com/v1alpha"
AUTH_SCOPES = ["https://www.googleapis.com/auth/analytics.edit"]
SCOPES = {
    "EVENT": "AUDIENCE_FILTER_SCOPE_WITHIN_SAME_EVENT",
    "SESSION": "AUDIENCE_FILTER_SCOPE_WITHIN_SAME_SESSION",
    "USER": "AUDIENCE_FILTER_SCOPE_ACROSS_ALL_SESSIONS",
}
STRING_OPS = {"equals": "EXACT", "begins_with": "BEGINS_WITH", "ends_with": "ENDS_WITH", "contains": "CONTAINS", "regex": "FULL_REGEXP"}
NUMBER_OPS = {"=": "EQUAL", "<": "LESS_THAN", ">": "GREATER_THAN"}
EXCLUSIONS = {"": None, "TEMPORARILY": "EXCLUDE_TEMPORARILY", "PERMANENTLY": "EXCLUDE_PERMANENTLY"}
REQUIRED_COLUMNS = {"audience_name", "field", "op", "value"}


def number(text: str) -> dict:
    text = text.strip()
    if re.fullmatch(r"-?\d+", text):
        return {"int64Value": text}
    try:
        value = float(text)
    except ValueError:
        value = float("nan")
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError(f"숫자가 아닙니다: {text!r}")
    return {"doubleValue": value}


def condition(field: str, op: str, value: str) -> dict:
    """CSV 한 행 → AudienceFilterExpression."""
    if len(value) > MAX_VALUE_LENGTH:
        raise ValueError(f"값이 {MAX_VALUE_LENGTH}자를 넘습니다")
    if field == "event":
        if op != "equals" or not value:
            raise ValueError("event 는 op=equals 와 이벤트 이름만 쓸 수 있습니다")
        return {"eventFilter": {"eventName": value}}
    negative = op.startswith("not_")
    base = op[4:] if negative else op
    body: dict = {"fieldName": field}
    if base == "empty":
        body["emptyFilter"] = {}
    elif not value:
        raise ValueError("value 가 비어 있습니다")
    elif base in STRING_OPS:
        body["stringFilter"] = {"matchType": STRING_OPS[base], "value": value}
    elif base == "in":
        values = [v.strip() for v in value.split("|") if v.strip()]
        if not values:
            raise ValueError("in 의 값이 비어 있습니다")
        body["inListFilter"] = {"values": values}
    elif base in NUMBER_OPS:
        body["numericFilter"] = {"operation": NUMBER_OPS[base], "value": number(value)}
    elif base == "between":
        ends = value.split("|")
        if len(ends) != 2:
            raise ValueError("between 은 '시작|끝' 형식입니다")
        body["betweenFilter"] = {"fromValue": number(ends[0]), "toValue": number(ends[1])}
    else:
        raise ValueError(f"모르는 op: {op!r}")
    expression = {"dimensionOrMetricFilter": body}
    return {"notExpression": expression} if negative else expression


def read_audiences(path: Path) -> list[dict]:
    """같은 audience_name 끼리 묶는다. 같은 group 은 OR, 다른 group 은 AND, clause 끼리도 AND."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise SystemExit(f"[오류] {path.name} 에 컬럼이 없습니다: {', '.join(sorted(missing))}")
        rows = [(i, {k: (v or "").strip() for k, v in r.items() if k}) for i, r in enumerate(reader, 2)]

    grouped: dict[str, list] = {}
    errors = []
    for line, row in rows:
        if not any(row.values()):
            continue
        if not row["audience_name"]:
            errors.append(f"{line}행: audience_name 이 비어 있습니다")
            continue
        grouped.setdefault(row["audience_name"], []).append((line, row))

    audiences = []
    for name, items in grouped.items():
        def single(column: str, default: str = "") -> str:
            values = {r.get(column, "") for _, r in items} - {""}
            if len(values) > 1:
                errors.append(f"{name}: {column} 값이 행마다 다릅니다 ({', '.join(sorted(values))})")
            return next(iter(sorted(values)), default)

        duration = single("duration_days", str(DEFAULT_DURATION_DAYS))
        if not duration.isdigit() or not 1 <= int(duration) <= 540:
            errors.append(f"{name}: duration_days 는 1 이상 540 이하 정수입니다 ({duration})")
            duration = str(DEFAULT_DURATION_DAYS)
        exclusion = single("exclusion").upper()
        if exclusion not in EXCLUSIONS:
            errors.append(f"{name}: exclusion 은 TEMPORARILY 또는 PERMANENTLY 입니다 ({exclusion})")
        if len(items) > MAX_CONDITIONS:
            errors.append(f"{name}: 조건이 {len(items)}개입니다 (최대 {MAX_CONDITIONS}개)")

        clauses: dict[str, dict] = {}
        for line, row in items:
            kind = (row.get("clause_type") or "INCLUDE").upper()
            scope = (row.get("scope") or DEFAULT_SCOPE).upper()
            if kind not in ("INCLUDE", "EXCLUDE"):
                errors.append(f"{line}행: clause_type 은 INCLUDE 또는 EXCLUDE 입니다 ({kind})")
                continue
            if scope not in SCOPES:
                errors.append(f"{line}행: scope 는 EVENT, SESSION, USER 중 하나입니다 ({scope})")
                continue
            clause = clauses.setdefault(row.get("clause") or "1", {"kind": kind, "scope": scope, "groups": {}})
            if (clause["kind"], clause["scope"]) != (kind, scope):
                errors.append(f"{line}행: 같은 clause 안에서는 clause_type 과 scope 가 같아야 합니다")
                continue
            try:
                expression = condition(row["field"], row["op"].lower(), row["value"])
            except ValueError as e:
                errors.append(f"{line}행: {e}")
                continue
            if not row["field"]:
                errors.append(f"{line}행: field 가 비어 있습니다")
            clause["groups"].setdefault(row.get("group") or "1", []).append(expression)
        kinds = {c["kind"] for c in clauses.values()}
        if clauses and "INCLUDE" not in kinds:
            errors.append(f"{name}: INCLUDE 조건이 하나는 있어야 합니다")
        if exclusion and "EXCLUDE" not in kinds:
            errors.append(f"{name}: exclusion 을 썼지만 EXCLUDE 조건이 없습니다")

        audience = {
            "displayName": name,
            "description": single("description", name),
            "membershipDurationDays": int(duration),
            "filterClauses": [
                {
                    "clauseType": c["kind"],
                    "simpleFilter": {
                        "scope": SCOPES[c["scope"]],
                        "filterExpression": {
                            "andGroup": {"filterExpressions": [{"orGroup": {"filterExpressions": g}} for g in c["groups"].values()]}
                        },
                    },
                }
                for c in clauses.values()
            ],
        }
        if "EXCLUDE" in kinds:
            audience["exclusionDurationMode"] = EXCLUSIONS.get(exclusion) or "EXCLUDE_TEMPORARILY"
        audiences.append(audience)
    if errors:
        raise SystemExit("[오류] 입력 CSV 를 고쳐 주세요\n  - " + "\n  - ".join(errors))
    if not audiences:
        raise SystemExit(f"[오류] {path.name} 에 잠재고객이 없습니다")
    return audiences


def normalized(value):
    """서버가 생략하는 기본값(false, 빈 값)과 순서를 무시하고 비교하기 위한 형태."""
    if isinstance(value, dict):
        return {k: normalized(v) for k, v in sorted(value.items()) if v is not False and v is not None}
    if isinstance(value, list):
        return sorted((normalized(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    return value


def same_definition(a: dict, b: dict) -> bool:
    keys = ("membershipDurationDays", "filterClauses", "exclusionDurationMode")
    return all(normalized(a.get(k)) == normalized(b.get(k)) for k in keys)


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
    parser = argparse.ArgumentParser(description="CSV 로 GA4 잠재고객 일괄 생성")
    parser.add_argument("--input", type=Path, default=INPUT_CSV)
    parser.add_argument("--property", default=PROPERTY_ID, help="숫자로 된 GA4 속성 ID")
    parser.add_argument("--apply", action="store_true", help="실제로 생성")
    parser.add_argument("--yes", action="store_true", help="--apply 의 y/N 확인 생략")
    parser.add_argument("--show-payload", action="store_true", help="보낼 JSON 출력")
    args = parser.parse_args(argv)
    if not args.input.exists():
        raise SystemExit(f"[오류] 입력 파일이 없습니다: {args.input}\n  audiences_input_example.csv 를 복사해 만드세요")

    audiences = read_audiences(args.input)
    ready = args.property.isdigit()
    session = session or (get_session() if ready else None)
    if args.apply and not ready:
        raise SystemExit("[오류] GA4_PROPERTY_ID 를 숫자로 된 속성 ID 로 지정하세요")
    if args.apply and session is None:
        raise SystemExit("[오류] 구글 인증을 찾지 못했습니다 (README 의 '인증' 참고)")

    existing = {}
    if session:
        existing = {a["displayName"]: a for a in list_audiences(session, args.property)}
    else:
        print("※ 속성 ID 나 인증이 없어 기존 잠재고객과는 비교하지 않았습니다 (CSV 검증만)\n")

    todo = []
    for a in audiences:
        old = existing.get(a["displayName"])
        status = "생성" if old is None else "이미 있음" if same_definition(a, old) else "이미 있음 (조건 다름, 확인 필요)"
        if old is None:
            todo.append(a)
        count = sum(len(g["orGroup"]["filterExpressions"]) for c in a["filterClauses"] for g in c["simpleFilter"]["filterExpression"]["andGroup"]["filterExpressions"])
        print(f"[{status}] {a['displayName']}  (조건 {count}개, {a['membershipDurationDays']}일)")
        if args.show_payload:
            print(json.dumps(a, ensure_ascii=False, indent=2))
    print(f"\n생성 {len(todo)}개 / 건너뜀 {len(audiences) - len(todo)}개" + (f" / 현재 속성에 {len(existing)}개" if session else ""))
    if session and len(existing) + len(todo) > MAX_AUDIENCES:
        print(f"⚠ 만들면 {len(existing) + len(todo)}개로 한도({MAX_AUDIENCES}개)를 넘습니다. 넘는 만큼 실패합니다")
    if not args.apply:
        print("미리보기입니다. 실제로 만들려면 --apply 를 붙이세요")
        return 0
    if not todo:
        return 0
    if not args.yes and input(f"속성 {args.property} 에 {len(todo)}개를 만들까요? [y/N] ").strip().lower() != "y":
        print("취소했습니다")
        return 1

    results = []
    for a in todo:
        # 생성은 자동 재시도하지 않는다. 응답만 끊긴 경우 같은 잠재고객이 두 번 생길 수 있다
        try:
            made = check(session.post(f"{API}/properties/{args.property}/audiences", json=a, timeout=TIMEOUT))
            results.append({"audience_name": a["displayName"], "status": "OK", "audience_id": made["name"].split("/")[-1], "message": ""})
        except requests.RequestException as e:
            results.append({"audience_name": a["displayName"], "status": "UNKNOWN", "audience_id": "", "message": f"응답 없음, ga4_audience_list.py 로 확인 필요: {type(e).__name__}"})
        except RuntimeError as e:
            results.append({"audience_name": a["displayName"], "status": "FAIL", "audience_id": "", "message": str(e)})
        r = results[-1]
        print(f"  {r['status']}  {r['audience_name']}  {r['audience_id'] or r['message']}")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"audience_create_{datetime.now():%y%m%d_%H%M%S}.csv"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    failed = sum(r["status"] != "OK" for r in results)
    print(f"\n성공 {len(results) - failed}개 / 실패 {failed}개 → {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except RuntimeError as e:
        sys.exit(f"[오류] {e}")
