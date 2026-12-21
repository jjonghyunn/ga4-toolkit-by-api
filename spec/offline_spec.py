# offline_spec.py
# 2026-12-21  Jonghyun Park w/ Claude
"""
GA4 속성 없이 하는 점검. 실행: python spec/offline_spec.py

1) 예시 CSV 로 만든 요청 본문을 구글이 공개한 API 명세(discovery)와 대조한다 (명세를 내려받으므로 인터넷 필요).
2) 가짜 세션으로 생성, 중복 방지, 나눠 받기, 재시도, 경고를 확인한다. 실제 GA4 에는 아무 요청도 보내지 않는다.
"""
import contextlib
import csv
import importlib.util
import io
import sys
import tempfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent


def load(path):
    spec = importlib.util.spec_from_file_location(Path(path).stem, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.OUTPUT_DIR = Path(tempfile.mkdtemp())
    return module


create = load("audience_maker/ga4_audience_create.py")
listing = load("audience_maker/ga4_audience_list.py")
archive = load("audience_maker/ga4_audience_archive.py")
extract = load("data_extract/ga4_extract_data.py")
setup = load("property_setup/ga4_property_setup.py")
AUDIENCES = ROOT / "audience_maker/audiences_input_example.csv"
REPORTS = ROOT / "data_extract/reports_input_example.csv"
SETUP = ROOT / "property_setup/property_setup_input_example.csv"


class Reply:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.ok, self.text = data, status, status < 400, str(data)

    def json(self):
        return self.data


class Fake:
    def __init__(self, handler):
        self.handler, self.calls = handler, []

    def _call(self, method, url, body):
        self.calls.append((method, url, body))
        result = self.handler(method, url, body)
        if isinstance(result, Exception):
            raise result
        return result

    def get(self, url, params=None, timeout=None):
        return self._call("GET", url, params or {})

    def post(self, url, json=None, timeout=None):
        return self._call("POST", url, json)

    def posts(self):
        return [c for c in self.calls if c[0] == "POST"]


def quiet(fn, *args, **kwargs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = fn(*args, **kwargs)
    return code, out.getvalue()


def fails(fn, *args):
    try:
        fn(*args)
    except (SystemExit, ValueError) as e:
        return str(e)
    raise AssertionError("오류가 나야 합니다")


def temp_csv(text):
    path = Path(tempfile.mkdtemp()) / "input.csv"
    path.write_text(text, encoding="utf-8")
    return path


def validate(schemas, name, value, where):
    """본문이 명세에 있는 필드, 타입, enum 만 쓰는지 확인."""
    fields = schemas[name].get("properties", {})
    assert isinstance(value, dict), where
    for key, item in value.items():
        assert key in fields, f"{where}.{key} 는 명세에 없음"
        rule, items = fields[key], [item]
        if rule.get("type") == "array":
            assert isinstance(item, list), f"{where}.{key}"
            rule, items = rule["items"], item
        for v in items:
            if "$ref" in rule:
                validate(schemas, rule["$ref"], v, f"{where}.{key}")
            else:
                kind = {"string": str, "boolean": bool, "integer": int, "number": (int, float)}[rule["type"]]
                assert isinstance(v, kind), f"{where}.{key}: {v!r}"
                assert "enum" not in rule or v in rule["enum"], f"{where}.{key}: {v!r}"


def discovery(api, version):
    response = requests.get(f"https://{api}.googleapis.com/$discovery/rest", params={"version": version}, timeout=30)
    response.raise_for_status()
    return response.json()["schemas"]


def spec_payloads_match_google_schema():
    alpha = discovery("analyticsadmin", "v1alpha")
    beta = discovery("analyticsadmin", "v1beta")
    data = discovery("analyticsdata", "v1beta")
    for a in create.read_audiences(AUDIENCES):
        validate(alpha, "GoogleAnalyticsAdminV1alphaAudience", a, a["displayName"])
    cases = [(o, "x") for o in create.STRING_OPS] + [(o, "1.5") for o in create.NUMBER_OPS]
    for op, value in cases + [("in", "a|b"), ("empty", ""), ("between", "1|2"), ("not_contains", "x")]:
        validate(alpha, "GoogleAnalyticsAdminV1alphaAudienceFilterExpression", create.condition("f", op, value), op)
    names = {"custom_dimension": "CustomDimension", "custom_metric": "CustomMetric", "key_event": "KeyEvent"}
    cost = {"type": "custom_metric", "name": "cost", "display_name": "", "scope": "", "measurement_unit": "CURRENCY", "restricted_type": "COST_DATA"}
    for kind, body in setup.read_items(SETUP) + [setup.build(cost)]:
        validate(beta, "GoogleAnalyticsAdminV1beta" + names[kind], body, kind)
    for name, _, request in extract.read_reports(REPORTS, None):
        validate(data, "RunReportRequest", {**request, "limit": "1", "offset": "0"}, name)
    cases = [(o, "x") for o in extract.STRING_OPS] + [(o, "1") for o in extract.NUMBER_OPS]
    for op, value in cases + [("in", "a|b"), ("empty", ""), ("between", "1|2.5"), ("not_in", "a")]:
        validate(data, "FilterExpression", extract.filter_expression(f"f {op} {value}")[1], op)


def spec_audience_groups():
    cart, email, countries = create.read_audiences(AUDIENCES)
    assert [c["clauseType"] for c in cart["filterClauses"]] == ["INCLUDE", "EXCLUDE"]
    assert cart["exclusionDurationMode"] == "EXCLUDE_TEMPORARILY" and "exclusionDurationMode" not in email

    def groups(audience):
        return [g["orGroup"]["filterExpressions"] for g in audience["filterClauses"][0]["simpleFilter"]["filterExpression"]["andGroup"]["filterExpressions"]]

    assert [len(g) for g in groups(email)] == [2, 1]
    assert "notExpression" in groups(countries)[1][0]


def spec_audience_input_errors():
    head = "audience_name,field,op,value,clause_type,scope\n"
    assert "모르는 op" in fails(create.read_audiences, temp_csv(head + "A,country,like,x,,\n"))
    assert "INCLUDE 조건" in fails(create.read_audiences, temp_csv(head + "A,country,equals,x,EXCLUDE,\n"))
    assert "최대 10개" in fails(create.read_audiences, temp_csv(head + "A,country,equals,x,,\n" * 11))
    assert "같아야" in fails(create.read_audiences, temp_csv(head + "A,country,equals,x,,USER\nA,city,equals,y,,EVENT\n"))
    assert "컬럼이 없습니다" in fails(create.read_audiences, temp_csv("a,b\n1,2\n"))


def spec_audience_create_flow():
    wanted = create.read_audiences(AUDIENCES)
    same = {**wanted[0], "name": "properties/1/audiences/9"}
    different = {**wanted[1], "name": "properties/1/audiences/8", "membershipDurationDays": 7}

    def handler(method, url, body):
        if method == "GET":  # 두 쪽으로 나눠 준다
            return Reply({"audiences": [different]}) if body.get("pageToken") else Reply({"audiences": [same], "nextPageToken": "p2"})
        return Reply({**body, "name": "properties/1/audiences/77"})

    base = ["--input", str(AUDIENCES), "--property", "1"]
    fake = Fake(handler)
    code, out = quiet(create.main, base, fake)
    assert code == 0 and not fake.posts(), "미리보기에서 전송하면 안 됨"
    assert "조건 다름" in out and "생성 1개" in out
    create.input = lambda _: "n"
    assert quiet(create.main, base + ["--apply"], fake)[0] == 1 and not fake.posts()
    code, _ = quiet(create.main, base + ["--apply", "--yes"], fake)
    assert code == 0 and [p[2]["displayName"] for p in fake.posts()] == ["Selected Countries"]

    broken = Fake(lambda m, u, b: Reply({"audiences": []}) if m == "GET" else requests.ReadTimeout())
    code, out = quiet(create.main, base + ["--apply", "--yes"], broken)
    assert code == 1 and len(broken.posts()) == 3 and "UNKNOWN" in out, "생성은 재시도하지 않아야 함"


def spec_audience_list_and_archive():
    found = {"audiences": [{"name": "properties/1/audiences/5", "displayName": "Cart"}]}
    fake = Fake(lambda m, u, b: Reply(found if m == "GET" else {}))
    assert "1개" in quiet(listing.main, ["--property", "1", "--search", "cart"], fake)[1]
    assert "없는 ID" in fails(lambda: quiet(archive.main, ["--property", "1", "--id", "6", "--apply"], fake))
    quiet(archive.main, ["--property", "1", "--id", "5"], fake)
    assert not fake.posts(), "미리보기에서 전송하면 안 됨"
    archive.input = lambda _: "2"
    assert quiet(archive.main, ["--property", "1", "--id", "5", "--apply"], fake)[0] == 1 and not fake.posts()
    archive.input = lambda _: "1"
    assert quiet(archive.main, ["--property", "1", "--id", "5", "--apply"], fake)[0] == 0
    assert fake.posts()[0][1].endswith("/audiences/5:archive")


def spec_extract_pages_retry_and_warnings():
    extract.PAGE_ROWS, extract.time.sleep = 2, lambda _: None
    data = [{"dimensionValues": [{"value": f"d{i}"}], "metricValues": [{"value": str(i)}]} for i in range(5)]
    state = {"first": True}

    def handler(method, url, body):
        if state.pop("first", None):
            return Reply({"error": {"message": "quota"}}, 429)
        start = int(body["offset"])
        meta = {"subjectToThresholding": True, "currencyCode": "USD"}
        return Reply({"rows": data[start:start + int(body["limit"])], "rowCount": 5, "metadata": meta})

    fake, out_dir = Fake(handler), Path(tempfile.mkdtemp())
    path = temp_csv("report_name,property_id,start_date,end_date,dimensions,metrics,filters\nr1,1,2026-01-01,2026-01-31,date,sessions,sessions > 0; country in A|B\n")
    base = ["--input", str(path), "--output-dir", str(out_dir)]
    code, out = quiet(extract.main, base, fake)
    assert code == 0 and "5행" in out and "임계값" in out
    assert [c[2]["offset"] for c in fake.calls] == ["0", "0", "2", "4"]
    assert "metricFilter" in fake.calls[0][2] and "dimensionFilter" in fake.calls[0][2]
    with open(next(out_dir.glob("r1_*.csv")), encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [r["date"] for r in rows] == ["d0", "d1", "d2", "d3", "d4"] and rows[0]["property_id"] == "1"

    denied = Fake(lambda *a: Reply({"error": {"message": "no access"}}, 403))
    code, out = quiet(extract.main, base, denied)
    assert code == 1 and len(denied.calls) == 1 and "no access" in out
    short = Fake(lambda m, u, b: Reply({"rows": data[:1] if b["offset"] == "0" else [], "rowCount": 5}))
    assert "행 수 불일치" in quiet(extract.main, base, short)[1]


def spec_extract_input_errors():
    base = {"dimensions": "date", "metrics": "sessions", "start_date": "2026-01-01", "end_date": "2026-01-02"}
    assert "늦습니다" in fails(extract.build_request, {**base, "end_date": "2025-01-01"})
    fails(extract.build_request, {**base, "start_date": "2026-02-31"})
    assert "모르는 연산자" in fails(extract.build_request, {**base, "filters": "country like x"})
    assert "9개" in fails(extract.build_request, {**base, "dimensions": "|".join("abcdefghij")})


def spec_setup_flow():
    def handler(method, url, body):
        if method == "POST":
            return Reply({**body, "name": "made"})
        if url.endswith("customDimensions"):
            return Reply({"customDimensions": [{"parameterName": "member_tier", "displayName": "Old Name", "scope": "USER"}]})
        return Reply({})

    fake = Fake(handler)
    assert quiet(setup.main, ["--input", str(SETUP), "--property", "1"], fake)[0] == 0 and not fake.posts()
    code, out = quiet(setup.main, ["--input", str(SETUP), "--property", "1", "--apply", "--yes"], fake)
    assert code == 0 and len(fake.posts()) == 4 and "Old Name ≠ Member Tier" in out
    base = {"type": "custom_metric", "name": "m", "display_name": "", "scope": ""}
    assert "restricted_type" in fails(setup.build, {**base, "measurement_unit": "CURRENCY"})
    assert "name 은" in fails(setup.build, {**base, "name": "1bad"})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    specs = [(n, f) for n, f in list(globals().items()) if n.startswith("spec_")]
    for name, fn in specs:
        fn()
        print("ok", name)
    print(f"{len(specs)} passed")
