# ga4_extract_data.py
# 2026-12-21  Jonghyun Park w/ Claude
"""
CSV 에 적은 보고서를 GA4 Data API(v1beta)로 추출해 CSV 로 저장한다. (읽기 전용)

입력 한 줄 = 보고서 1개. 조건(filters)을 넣어 추출하므로 과거 기간에도 바로 적용된다.
행이 많으면 나눠 받고, 받은 행 수를 서버가 알려 준 전체 행 수와 비교한다.
샘플링, 임계값 적용, (other) 묶음이 있으면 경고하고 결과 요약에 남긴다.

사용 예
  python ga4_extract_data.py --dry-run          # 요청 내용만 출력 (인증 불필요)
  python ga4_extract_data.py --check            # 측정기준과 측정항목을 같이 쓸 수 있는지 서버에 확인
  python ga4_extract_data.py                    # 추출
  python ga4_extract_data.py --only channel_daily
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import google.auth
import requests
from google.auth.exceptions import DefaultCredentialsError
from google.auth.transport.requests import AuthorizedSession

# ════════════════════════════════════════════════════════════════════
# 사용자가 바꿔야 하는 부분
# ════════════════════════════════════════════════════════════════════

# ─── 대상 속성 ───  CSV 의 property_id 가 비어 있을 때 쓴다 (숫자로 된 속성 ID)
PROPERTY_ID = os.environ.get("GA4_PROPERTY_ID", "YOUR_PROPERTY_ID")

# ─── 입력 / 출력 ───
INPUT_CSV = Path(__file__).resolve().parent / "reports_input.csv"
OUTPUT_DIR = Path(__file__).resolve().parent / "output"

# ─── 요청 ───
PAGE_ROWS = 100_000        # 한 번에 받을 행 수 (API 최대 250,000)
MAX_TRIES = 4              # 429, 5xx, 연결 오류 때 시도 횟수
TIMEOUT = 120

# ════════════════════════════════════════════════════════════════════
# 내부 사용
# ════════════════════════════════════════════════════════════════════
API = "https://analyticsdata.googleapis.com/v1beta"
AUTH_SCOPES = ["https://www.googleapis.com/auth/analytics.readonly"]
MAX_DIMENSIONS, MAX_METRICS = 9, 10
REQUIRED_COLUMNS = {"report_name", "start_date", "end_date", "dimensions", "metrics"}
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}|today|yesterday|\d+daysAgo")
FILTER_RE = re.compile(r"^(\S+)\s+(\S+)(?:\s+(.*))?$")
STRING_OPS = {"equals": "EXACT", "begins_with": "BEGINS_WITH", "ends_with": "ENDS_WITH", "contains": "CONTAINS", "regex": "FULL_REGEXP", "partial_regex": "PARTIAL_REGEXP"}
NUMBER_OPS = {"=": "EQUAL", "<": "LESS_THAN", "<=": "LESS_THAN_OR_EQUAL", ">": "GREATER_THAN", ">=": "GREATER_THAN_OR_EQUAL"}
META_WARNINGS = {
    "samplingMetadatas": "샘플링된 결과",
    "subjectToThresholding": "임계값 적용으로 일부 행이 빠질 수 있음",
    "dataLossFromOtherRow": "(other) 행으로 묶인 값 있음",
    "dataTruncationReasons": "데이터가 잘렸음",
}


def split(text: str) -> list[str]:
    return [v.strip() for v in text.split("|") if v.strip()]


def number(text: str) -> dict:
    text = text.strip()
    if re.fullmatch(r"-?\d+", text):
        return {"int64Value": text}
    if re.fullmatch(r"-?\d*\.\d+", text):
        return {"doubleValue": float(text)}
    raise ValueError(f"숫자가 아닙니다: {text!r}")


def filter_expression(text: str) -> tuple[str, dict]:
    """'field op value' 한 조건 → (필드명, FilterExpression)."""
    match = FILTER_RE.match(text.strip())
    if not match:
        raise ValueError(f"조건은 '필드 연산자 값' 형식입니다: {text!r}")
    field, op, value = match[1], match[2].lower(), (match[3] or "").strip()
    negative = op.startswith("not_")
    base = op[4:] if negative else op
    body: dict = {"fieldName": field}
    if base == "empty":
        body["emptyFilter"] = {}
    elif not value:
        raise ValueError(f"값이 비어 있습니다: {text!r}")
    elif base in STRING_OPS:
        body["stringFilter"] = {"matchType": STRING_OPS[base], "value": value}
    elif base == "in":
        if not split(value):
            raise ValueError(f"in 의 값이 비어 있습니다: {text!r}")
        body["inListFilter"] = {"values": split(value)}
    elif base in NUMBER_OPS:
        body["numericFilter"] = {"operation": NUMBER_OPS[base], "value": number(value)}
    elif base == "between":
        ends = split(value)
        if len(ends) != 2:
            raise ValueError(f"between 은 '시작|끝' 형식입니다: {text!r}")
        body["betweenFilter"] = {"fromValue": number(ends[0]), "toValue": number(ends[1])}
    else:
        raise ValueError(f"모르는 연산자: {op!r}")
    expression = {"filter": body}
    return field, {"notExpression": expression} if negative else expression


def combine(expressions: list[dict]) -> dict:
    return expressions[0] if len(expressions) == 1 else {"andGroup": {"expressions": expressions}}


def build_request(row: dict) -> dict:
    dimensions, metrics = split(row["dimensions"]), split(row["metrics"])
    if not metrics:
        raise ValueError("metrics 가 비어 있습니다")
    if len(dimensions) > MAX_DIMENSIONS or len(metrics) > MAX_METRICS:
        raise ValueError(f"측정기준은 {MAX_DIMENSIONS}개, 측정항목은 {MAX_METRICS}개까지입니다")
    if len(set(dimensions)) != len(dimensions) or len(set(metrics)) != len(metrics):
        raise ValueError("같은 측정기준이나 측정항목이 두 번 들어 있습니다")
    for column in ("start_date", "end_date"):
        if not DATE_RE.fullmatch(row[column]):
            raise ValueError(f"{column} 형식이 잘못됐습니다: {row[column]!r}")
        if "-" in row[column]:
            datetime.strptime(row[column], "%Y-%m-%d")
    if "-" in row["start_date"] and "-" in row["end_date"] and row["start_date"] > row["end_date"]:
        raise ValueError("start_date 가 end_date 보다 늦습니다")
    request: dict = {
        "dateRanges": [{"startDate": row["start_date"], "endDate": row["end_date"]}],
        "dimensions": [{"name": d} for d in dimensions],
        "metrics": [{"name": m} for m in metrics],
        # 나눠 받을 때 행이 겹치거나 빠지지 않도록 모든 측정기준으로 순서를 고정한다
        "orderBys": [{"dimension": {"dimensionName": d}} for d in dimensions],
    }
    on_dimension, on_metric = [], []
    for text in (row.get("filters") or "").split(";"):
        if text.strip():
            field, expression = filter_expression(text)
            (on_metric if field in metrics else on_dimension).append(expression)
    if on_dimension:
        request["dimensionFilter"] = combine(on_dimension)
    if on_metric:
        request["metricFilter"] = combine(on_metric)
    if row.get("currency"):
        request["currencyCode"] = row["currency"].upper()
    return request


def read_reports(path: Path, only: list[str] | None) -> list[tuple[str, str, dict]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise SystemExit(f"[오류] {path.name} 에 컬럼이 없습니다: {', '.join(sorted(missing))}")
        rows = [(i, {k: (v or "").strip() for k, v in r.items() if k}) for i, r in enumerate(reader, 2)]
    reports, errors, seen = [], [], set()
    for line, row in rows:
        if not any(row.values()) or (only and row["report_name"] not in only):
            continue
        property_id = row.get("property_id") or PROPERTY_ID
        try:
            if not re.fullmatch(r"[\w-]+", row["report_name"]):
                raise ValueError("report_name 은 글자, 숫자, _, - 만 쓸 수 있습니다 (파일명이 됩니다)")
            if (row["report_name"], property_id) in seen:
                raise ValueError("report_name 과 property_id 가 같은 행이 또 있습니다")
            seen.add((row["report_name"], property_id))
            reports.append((row["report_name"], property_id, build_request(row)))
        except ValueError as e:
            errors.append(f"{line}행: {e}")
    if errors:
        raise SystemExit("[오류] 입력 CSV 를 고쳐 주세요\n  - " + "\n  - ".join(errors))
    if not reports:
        raise SystemExit("[오류] 실행할 보고서가 없습니다")
    return reports


def get_session() -> AuthorizedSession | None:
    try:
        credentials, _ = google.auth.default(scopes=AUTH_SCOPES)
    except DefaultCredentialsError:
        return None
    return AuthorizedSession(credentials)


def post(session, url: str, body: dict) -> dict:
    """읽기 요청이라 다시 보내도 안전하다. 일시 오류만 간격을 늘려 재시도한다."""
    message = ""
    for attempt in range(1, MAX_TRIES + 1):
        try:
            response = session.post(url, json=body, timeout=TIMEOUT)
        except requests.RequestException as e:
            message = f"연결 오류: {type(e).__name__}"
        else:
            if response.ok:
                return response.json()
            try:
                message = f"HTTP {response.status_code}: {response.json()['error']['message']}"
            except (ValueError, KeyError, TypeError):
                message = f"HTTP {response.status_code}: {response.text[:300]}"
            if response.status_code != 429 and response.status_code < 500:
                raise RuntimeError(message)
        if attempt < MAX_TRIES:
            time.sleep(2**attempt)
    raise RuntimeError(f"{message} ({MAX_TRIES}번 시도)")


def run_report(session, property_id: str, request: dict) -> tuple[list[str], list[list[str]], list[str], dict]:
    rows, warnings, offset = [], [], 0
    while True:
        body = {**request, "limit": str(PAGE_ROWS), "offset": str(offset)}
        data = post(session, f"{API}/properties/{property_id}:runReport", body)
        page = data.get("rows", [])
        rows += [[v.get("value", "") for v in r.get("dimensionValues", []) + r.get("metricValues", [])] for r in page]
        meta, total = data.get("metadata", {}), int(data.get("rowCount", 0))
        for key, text in META_WARNINGS.items():
            if meta.get(key) and text not in warnings:
                warnings.append(text)
        offset += len(page)
        if not page or offset >= total:
            break
    if len(rows) != total:
        warnings.append(f"행 수 불일치: 받은 {len(rows)} / 전체 {total}")
    header = [d["name"] for d in request["dimensions"]] + [m["name"] for m in request["metrics"]]
    return header, rows, warnings, meta


def check_report(session, property_id: str, request: dict) -> list[str]:
    body = {k: request[k] for k in ("dimensions", "metrics", "dimensionFilter", "metricFilter") if k in request}
    data = post(session, f"{API}/properties/{property_id}:checkCompatibility", {**body, "compatibilityFilter": "INCOMPATIBLE"})
    asked = {x["name"] for x in request["dimensions"] + request["metrics"]}
    bad = [d["dimensionMetadata"]["apiName"] for d in data.get("dimensionCompatibilities", [])]
    bad += [m["metricMetadata"]["apiName"] for m in data.get("metricCompatibilities", [])]
    return [name for name in bad if name in asked]


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def main(argv=None, session=None) -> int:
    parser = argparse.ArgumentParser(description="GA4 보고서 일괄 추출")
    parser.add_argument("--input", type=Path, default=INPUT_CSV)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--only", nargs="+", help="이 report_name 만 실행")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="요청 내용만 출력")
    mode.add_argument("--check", action="store_true", help="측정기준, 측정항목 조합만 확인")
    args = parser.parse_args(argv)
    if not args.input.exists():
        raise SystemExit(f"[오류] 입력 파일이 없습니다: {args.input}\n  reports_input_example.csv 를 복사해 만드세요")
    reports = read_reports(args.input, args.only)
    if args.dry_run:
        for name, property_id, request in reports:
            print(f"[{name}] properties/{property_id}\n{json.dumps(request, ensure_ascii=False, indent=2)}")
        return 0
    bad_ids = sorted({p for _, p, _ in reports if not p.isdigit()})
    if bad_ids:
        raise SystemExit(f"[오류] 속성 ID 는 숫자입니다: {', '.join(bad_ids)} (CSV 의 property_id 또는 GA4_PROPERTY_ID)")
    session = session or get_session()
    if session is None:
        raise SystemExit("[오류] 구글 인증을 찾지 못했습니다 (README 의 '인증' 참고)")

    ts, summary, failed = f"{datetime.now():%y%m%d_%H%M%S}", [], 0
    for name, property_id, request in reports:
        try:
            if args.check:
                bad = check_report(session, property_id, request)
                failed += bool(bad)
                print(f"[{name}] " + (f"같이 쓸 수 없음: {', '.join(bad)}" if bad else "OK"))
                continue
            header, rows, warnings, meta = run_report(session, property_id, request)
        except RuntimeError as e:
            failed += 1
            print(f"[{name}] 실패: {e}")
            summary.append([name, property_id, "FAIL", 0, str(e), "", "", ""])
            continue
        period = request["dateRanges"][0]
        fixed = [property_id, period["startDate"], period["endDate"]]
        path = args.output_dir / f"{name}_{property_id}_{ts}.csv"
        write_csv(path, ["property_id", "start_date", "end_date"] + header, [fixed + r for r in rows])
        print(f"[{name}] {len(rows):,}행 → {path.name}" + (f"  ⚠ {' / '.join(warnings)}" if warnings else ""))
        summary.append([name, property_id, "WARN" if warnings else "OK", len(rows), " / ".join(warnings), meta.get("currencyCode", ""), meta.get("timeZone", ""), path.name])
    if summary and not args.check:
        write_csv(args.output_dir / f"_summary_{ts}.csv", ["report_name", "property_id", "status", "rows", "message", "currency", "time_zone", "file"], summary)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
