# webapp_spec.py
# 2026-12-21  Jonghyun Park w/ Claude
"""
웹 화면 점검. 실행: python spec/webapp_spec.py  (streamlit 필요, 뒤에 이름을 붙이면 그 항목만)

임시 폴더에 복사한 사본에서 실행한다. 실제 입력 CSV 와 설정을 건드리지 않고, GA4 에 요청을 보내지 않는다.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from streamlit.testing.v1 import AppTest

SOURCE = Path(__file__).resolve().parent.parent
ROOT = Path(tempfile.mkdtemp()) / "ga4"
shutil.copytree(SOURCE, ROOT, ignore=shutil.ignore_patterns(".git", "output", "_jobs", "local_settings.json", "*_input.csv", "__pycache__"))
SETTINGS = ROOT / "settings.json"
os.environ["GA4_WEB_SETTINGS"] = str(SETTINGS)
for name in ("GA4_PROPERTY_ID", "GOOGLE_APPLICATION_CREDENTIALS"):
    os.environ.pop(name, None)
APP = ROOT / "webapp" / "app.py"
CREATE = ROOT / "audience_maker" / "ga4_audience_create.py"


def open_page(name):
    at = AppTest.from_file(str(APP), default_timeout=40)
    at.run()
    at.sidebar.radio[0].set_value(name).run()
    assert not at.exception, at.exception
    return at


def button(at, key):
    return next(b for b in at.button if b.key == key)


def spec_every_page_opens():
    for name in ("설정", "보고서 추출", "잠재고객 만들기", "잠재고객 목록", "속성 설정", "결과 파일"):
        assert open_page(name).title[0].value, name


def spec_settings_saved_without_key_content():
    at = open_page("설정")
    at.text_input[0].set_value(" 123 ")
    at.text_input[1].set_value('"~/none.json"')
    at.button[0].click().run()
    saved = json.loads(SETTINGS.read_text(encoding="utf-8"))
    assert saved == {"property_id": "123", "credentials": str(Path("~/none.json").expanduser())}
    assert any("인증 파일" in w.value for w in at.warning)
    SETTINGS.unlink()


def spec_extract_dry_run_without_login():
    at = open_page("보고서 추출")
    assert button(at, "extract_추출").disabled and not button(at, "extract_요청 미리보기").disabled
    button(at, "extract_요청 미리보기").click().run()
    assert not at.exception and any("channel_daily" in c.value for c in at.code)
    assert (ROOT / "data_extract" / "reports_input.csv").read_bytes().startswith(b"\xef\xbb\xbfreport_name")


def spec_apply_locked_without_login():
    for page, tool in (("잠재고객 만들기", "audience"), ("속성 설정", "setup")):
        at = open_page(page)
        button(at, f"{tool}_preview").click().run()
        assert not at.exception and any("미리보기입니다" in c.value for c in at.code), (page, [e.value for e in at.exception], [c.value for c in at.code])
        assert button(at, f"{tool}_apply").disabled and at.checkbox[0].disabled


def spec_apply_needs_preview_and_runs_once():
    # 실제 전송 대신 받은 인자만 적는 가짜 스크립트로 바꾼다 (임시 사본 안에서만)
    original, calls = CREATE.read_text(encoding="utf-8"), ROOT / "calls.txt"
    CREATE.write_text(f"import sys\nopen({str(calls)!r}, 'a').write(' '.join(sys.argv[3:]) + '|')\nprint('done')\n", encoding="utf-8")
    key = ROOT / "key.json"
    key.write_text("{}", encoding="utf-8")
    SETTINGS.write_text(json.dumps({"property_id": "123", "credentials": str(key)}), encoding="utf-8")
    try:
        at = open_page("잠재고객 만들기")
        assert button(at, "audience_apply").disabled
        button(at, "audience_preview").click().run()
        assert button(at, "audience_apply").disabled, "확인 체크 전에는 잠겨 있어야 함"
        at.checkbox[0].check().run()
        assert not button(at, "audience_apply").disabled
        button(at, "audience_apply").click().run()
        assert not at.exception and button(at, "audience_apply").disabled, "반영 뒤에는 다시 잠겨야 함"
        assert calls.read_text() == "|--apply --yes|"
        # 설정이 바뀌면 이전 미리보기로 반영할 수 없다
        button(at, "audience_preview").click().run()
        SETTINGS.write_text(json.dumps({"property_id": "456", "credentials": str(key)}), encoding="utf-8")
        at.run()
        assert at.checkbox[0].disabled and button(at, "audience_apply").disabled
    finally:
        CREATE.write_text(original, encoding="utf-8")
        SETTINGS.unlink()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    specs = [(n, f) for n, f in list(globals().items()) if n.startswith("spec_") and (not sys.argv[1:] or n in sys.argv[1:])]
    for name, fn in specs:
        fn()
        print("ok", name)
    print(f"{len(specs)} passed")
