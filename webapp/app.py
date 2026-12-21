# app.py
# 2026-12-21  Jonghyun Park w/ Claude
"""GA4 Toolkit 웹 화면. 폴더 위의 run_web.py / run_web.bat(윈도우) / run_web.command(맥) 로 실행한다.

화면은 입력 CSV 를 편집하고 기존 스크립트를 그대로 실행한다. 명령줄과 결과가 같다.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import google.auth
import pandas as pd
import requests
import streamlit as st
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import AuthorizedSession

# ════════ 설정 ════════
ROOT = Path(__file__).resolve().parent.parent
SETTINGS_FILE = Path(os.environ.get("GA4_WEB_SETTINGS", ROOT / "webapp" / "local_settings.json"))
JOBS_DIR = ROOT / "webapp" / "_jobs"
MAX_PREVIEW_ROWS = 1000

# ════════ 도구 ════════
AUDIENCE_OPS = ["equals", "contains", "begins_with", "ends_with", "regex", "in", "=", "<", ">", "between", "empty",
                "not_equals", "not_contains", "not_begins_with", "not_ends_with", "not_regex", "not_in", "not_empty"]
TOOLS = {
    "extract": {
        "script": "data_extract/ga4_extract_data.py", "input": "data_extract/reports_input.csv",
        "example": "data_extract/reports_input_example.csv", "guide": "data_extract/README.md", "choices": {},
    },
    "audience": {
        "script": "audience_maker/ga4_audience_create.py", "input": "audience_maker/audiences_input.csv",
        "example": "audience_maker/audiences_input_example.csv", "guide": "audience_maker/README.md",
        "choices": {"exclusion": ["", "TEMPORARILY", "PERMANENTLY"], "clause_type": ["", "INCLUDE", "EXCLUDE"],
                    "scope": ["", "EVENT", "SESSION", "USER"], "op": AUDIENCE_OPS},
    },
    "setup": {
        "script": "property_setup/ga4_property_setup.py", "input": "property_setup/property_setup_input.csv",
        "example": "property_setup/property_setup_input_example.csv", "guide": "property_setup/README.md",
        "choices": {"type": ["custom_dimension", "custom_metric", "key_event"], "scope": ["", "EVENT", "USER", "ITEM"],
                    "measurement_unit": ["", "STANDARD", "CURRENCY", "FEET", "METERS", "KILOMETERS", "MILES", "MILLISECONDS", "SECONDS", "MINUTES", "HOURS"],
                    "restricted_type": ["", "COST_DATA", "REVENUE_DATA"],
                    "counting_method": ["", "ONCE_PER_EVENT", "ONCE_PER_SESSION"]},
    },
}
SCOPES = ["https://www.googleapis.com/auth/analytics.readonly"]


# ─── 설정 저장 ───  속성 ID 와 키 파일의 경로만 적는다 (키 내용은 저장하지 않음)
def load_settings() -> dict:
    saved = {}
    if SETTINGS_FILE.exists():
        try:
            saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except ValueError:
            st.warning(f"설정 파일을 읽지 못했습니다: {SETTINGS_FILE.name}")
    return {
        "property_id": saved.get("property_id") or os.environ.get("GA4_PROPERTY_ID", ""),
        "credentials": saved.get("credentials") or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", ""),
    }


def clean_path(text: str) -> str:
    text = text.strip().strip("\"'")
    return str(Path(text).expanduser()) if text else ""


def tool_env(settings: dict) -> dict:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", "GA4_PROPERTY_ID": settings["property_id"] or "YOUR_PROPERTY_ID"}
    env.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
    if settings["credentials"]:
        env["GOOGLE_APPLICATION_CREDENTIALS"] = settings["credentials"]
    return env


def problem(settings: dict) -> str:
    """실행할 수 없는 이유. 문제가 없으면 빈 문자열."""
    if not settings["property_id"].isdigit():
        return "설정에서 숫자로 된 속성 ID 를 입력하세요."
    if settings["credentials"] and not Path(settings["credentials"]).is_file():
        return "인증 파일을 찾을 수 없습니다. 설정에서 경로를 확인하세요."
    if not settings["credentials"]:
        try:
            google.auth.default(scopes=SCOPES)
        except GoogleAuthError:
            return "설정에서 서비스 계정 JSON 파일의 경로를 입력하세요."
    return ""


# ─── 실행 ───
def run_tool(tool: str, args: list[str], settings: dict) -> tuple[int, str]:
    """로그를 파일로 받는다. 도중에 화면이 새로고침돼도 스크립트는 끝까지 실행된다."""
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    log = JOBS_DIR / f"{tool}_{datetime.now():%y%m%d_%H%M%S_%f}.log"
    with open(log, "wb") as f:
        process = subprocess.Popen(
            [sys.executable, str(ROOT / TOOLS[tool]["script"]), *args],
            cwd=ROOT, env=tool_env(settings), stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
        )
    box = st.empty()
    with st.spinner("실행 중입니다"):
        while process.poll() is None:
            box.code(log.read_text(encoding="utf-8", errors="replace")[-6000:] or "...", language=None)
            time.sleep(0.4)
    box.empty()
    return process.returncode, log.read_text(encoding="utf-8", errors="replace")


def show(result: tuple[int, str]) -> None:
    code, text = result
    (st.success if code == 0 else st.error)("끝났습니다" if code == 0 else "오류가 있거나 일부가 실패했습니다")
    st.code(text or "(출력 없음)", language=None)


# ─── 표 편집 ───
def read_table(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def table_bytes(table: pd.DataFrame) -> bytes:
    table = table.fillna("").astype(str)
    table = table[table.apply(lambda row: any(v.strip() for v in row), axis=1)]
    return table.to_csv(index=False, lineterminator="\n").encode("utf-8-sig")


def editor(tool: str) -> bytes:
    """입력 표를 보여 주고 현재 내용을 CSV 바이트로 돌려준다."""
    spec, state = TOOLS[tool], st.session_state
    source, example = ROOT / spec["input"], ROOT / spec["example"]
    if f"{tool}_table" not in state:
        state[f"{tool}_table"] = read_table(source if source.exists() else example)
        state[f"{tool}_version"] = 0
    if not source.exists():
        st.info("예시 내용입니다. 고쳐서 쓰세요. 저장하거나 실행하면 입력 파일이 만들어집니다.")
    base = state[f"{tool}_table"]
    config = {
        name: st.column_config.SelectboxColumn(options=list(dict.fromkeys(options + [v for v in base[name] if v])))
        for name, options in spec["choices"].items() if name in base
    }
    edited = st.data_editor(base, num_rows="dynamic", hide_index=True, column_config=config, key=f"{tool}_editor_{state[f'{tool}_version']}")
    data = table_bytes(edited)
    left, middle, _ = st.columns([1, 1.4, 4])
    if left.button("저장", key=f"{tool}_save"):
        source.write_bytes(data)
        st.toast(f"{source.name} 저장됨")
    if middle.button("예시로 되돌리기", key=f"{tool}_reset", help="화면의 표만 바꿉니다. 저장하기 전에는 파일이 그대로입니다."):
        state[f"{tool}_table"] = read_table(example)
        state[f"{tool}_version"] += 1
        st.rerun()
    with st.expander("입력 방법"):
        st.markdown((ROOT / spec["guide"]).read_text(encoding="utf-8"))
    return data


# ─── 화면 ───
def page_settings(settings: dict) -> None:
    st.title("설정")
    st.caption("속성 ID 와 인증 파일의 경로만 이 PC 에 저장합니다. 키 내용은 저장하지 않습니다.")
    with st.form("settings"):
        property_id = st.text_input("GA4 속성 ID", settings["property_id"], help="관리 → 속성 세부정보의 숫자입니다. G- 로 시작하는 측정 ID 가 아닙니다.")
        credentials = st.text_input("서비스 계정 JSON 파일 경로", settings["credentials"], help="비워 두면 이 PC 의 구글 기본 인증(ADC)을 씁니다.")
        saved = st.form_submit_button("저장", type="primary")
    if saved:
        settings = {"property_id": property_id.strip(), "credentials": clean_path(credentials)}
        SETTINGS_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
        st.success("저장했습니다")
    reason = problem(settings)
    if reason:
        st.warning(reason)
    if st.button("연결 확인", disabled=bool(reason)):
        try:
            if settings["credentials"]:
                credential, _ = google.auth.load_credentials_from_file(settings["credentials"], scopes=SCOPES)
            else:
                credential, _ = google.auth.default(scopes=SCOPES)
            session = AuthorizedSession(credential)
            for label, url in (("Admin API", "https://analyticsadmin.googleapis.com/v1beta/properties/{}"), ("Data API", "https://analyticsdata.googleapis.com/v1beta/properties/{}/metadata")):
                reply = session.get(url.format(settings["property_id"]), timeout=30)
                if reply.ok:
                    st.success(f"{label} 연결됨" + (f": {reply.json().get('displayName', '')}" if label == "Admin API" else ""))
                else:
                    st.error(f"{label} 실패 (HTTP {reply.status_code}): {reply.text[:300]}")
        except (GoogleAuthError, requests.RequestException, ValueError, OSError) as e:
            st.error(f"연결하지 못했습니다: {e}")


def page_extract(settings: dict) -> None:
    st.title("보고서 추출")
    st.caption("한 줄이 보고서 하나입니다. GA4 를 바꾸지 않습니다.")
    data = editor("extract")
    reason = problem(settings)
    if reason:
        st.warning(f"{reason} 요청 미리보기는 지금도 됩니다.")
    columns = st.columns([1.3, 1.3, 1, 3])
    actions = [("요청 미리보기", ["--dry-run"], False), ("항목 조합 확인", ["--check"], bool(reason)), ("추출", [], bool(reason))]
    chosen = None
    for column, (label, args, off) in zip(columns, actions):
        if column.button(label, disabled=off, type="primary" if label == "추출" else "secondary", key=f"extract_{label}"):
            chosen = args
    if chosen is not None:
        source = ROOT / TOOLS["extract"]["input"]
        source.write_bytes(data)
        st.session_state["extract_result"] = run_tool("extract", ["--input", str(source), *chosen], settings)
    if "extract_result" in st.session_state:
        show(st.session_state["extract_result"])
        st.caption("추출한 파일은 왼쪽 '결과 파일' 에서 볼 수 있습니다.")


def page_apply(tool: str, title: str, caption: str, verb: str, settings: dict) -> None:
    """미리보기 → 확인 → 반영. 미리보기 뒤에 표나 설정이 바뀌면 다시 미리보기를 해야 한다."""
    state = st.session_state
    st.title(title)
    st.caption(caption)
    data = editor(tool)
    source = ROOT / TOOLS[tool]["input"]
    reason = problem(settings)
    token = hashlib.sha256(data + json.dumps(settings, sort_keys=True).encode()).hexdigest()
    if reason:
        st.warning(f"{reason} 지금은 입력 표 점검만 됩니다.")
    if st.button("미리보기", type="primary", key=f"{tool}_preview"):
        source.write_bytes(data)
        result = run_tool(tool, ["--input", str(source)], settings)
        state[f"{tool}_result"] = result
        state[f"{tool}_ready"] = token if result[0] == 0 and not reason else ""
    if f"{tool}_result" in state:
        show(state[f"{tool}_result"])
    st.divider()
    ready = bool(token) and state.get(f"{tool}_ready") == token
    if not ready:
        st.caption(f"미리보기가 성공하면 {verb}할 수 있습니다. 표나 설정을 바꾸면 다시 미리보기를 하세요.")
    agreed = st.checkbox(f"미리보기를 확인했고, 속성 {settings['property_id'] or '(없음)'} 에 {verb}합니다", disabled=not ready, key=f"{tool}_agree_{token[:12]}")
    if st.button(f"GA4 에 {verb}", disabled=not (ready and agreed), key=f"{tool}_apply"):
        state[f"{tool}_ready"] = ""  # 두 번 눌러도 한 번만 실행
        source.write_bytes(data)
        state[f"{tool}_result"] = run_tool(tool, ["--input", str(source), "--apply", "--yes"], settings)
        st.rerun()


def page_audience_list(settings: dict) -> None:
    st.title("잠재고객 목록")
    st.caption("보관 처리는 복구할 수 없어 화면에 두지 않았습니다. 명령줄의 ga4_audience_archive.py 를 쓰세요.")
    reason = problem(settings)
    if reason:
        st.warning(reason)
    search = st.text_input("이름 검색")
    if st.button("조회", type="primary", disabled=bool(reason)):
        TOOLS["list"] = {"script": "audience_maker/ga4_audience_list.py"}
        st.session_state["list_result"] = run_tool("list", ["--search", search], settings)
    if "list_result" in st.session_state:
        show(st.session_state["list_result"])
        st.caption("조건까지 담긴 CSV 는 '결과 파일' 에 있습니다.")


def page_results(_: dict) -> None:
    st.title("결과 파일")
    files = [p for folder in ("data_extract", "audience_maker", "property_setup") for p in (ROOT / folder / "output").glob("*.csv")]
    files += list(JOBS_DIR.glob("*.log"))
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        st.info("아직 결과가 없습니다.")
        return
    path = st.selectbox("파일", files, format_func=lambda p: f"{p.parent.parent.name}/{p.name}" if p.suffix == ".csv" else f"실행 기록/{p.name}")
    raw = path.read_bytes()
    st.download_button("내려받기", raw, file_name=path.name)
    if path.suffix == ".log":
        st.code(raw.decode("utf-8", "replace"), language=None)
        return
    table = read_table(path)
    st.caption(f"{len(table):,}행" + (f" (처음 {MAX_PREVIEW_ROWS:,}행만 표시)" if len(table) > MAX_PREVIEW_ROWS else ""))
    st.dataframe(table.head(MAX_PREVIEW_ROWS), hide_index=True)


PAGES = {
    "설정": page_settings,
    "보고서 추출": page_extract,
    "잠재고객 만들기": lambda s: page_apply("audience", "잠재고객 만들기", "같은 이름이 이미 있으면 만들지 않습니다. 만든 뒤에는 조건을 바꿀 수 없습니다.", "생성", s),
    "잠재고객 목록": page_audience_list,
    "속성 설정": lambda s: page_apply("setup", "속성 설정", "맞춤 측정기준, 맞춤 측정항목, 주요 이벤트를 등록합니다. 이미 있는 항목은 건드리지 않습니다.", "등록", s),
    "결과 파일": page_results,
}

st.set_page_config(page_title="GA4 Toolkit", page_icon=":material/analytics:", layout="wide")
current = load_settings()
with st.sidebar:
    st.header("GA4 Toolkit")
    page = st.radio("화면", list(PAGES), label_visibility="collapsed", key="page")
    st.divider()
    st.caption(f"속성 ID: {current['property_id'] or '설정 필요'}")
PAGES[page](current)
