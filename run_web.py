# run_web.py
# 2026-12-21  Jonghyun Park w/ Claude
"""웹 화면 실행 (윈도우, 맥, 리눅스 공통).

필요한 패키지가 지금 파이썬에 있으면 그대로 쓰고, 없으면 홈 폴더 아래 전용 가상환경을 만들어 설치한다.
맥 Homebrew 파이썬처럼 전역 설치를 막는 환경에서도 되고, 기존 파이썬 환경을 건드리지 않는다.
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VENV = Path(os.environ.get("GA4_WEB_VENV", Path.home() / ".ga4-toolkit" / "venv"))
REQUIREMENTS = [HERE / "requirements.txt", HERE / "webapp" / "requirements.txt"]
URL = "http://localhost:8511"
CHECK = "import streamlit, pandas, requests, google.auth"


def installed_here() -> bool:
    try:
        return all(importlib.util.find_spec(name) for name in ("streamlit", "pandas", "requests", "google.auth"))
    except ModuleNotFoundError:
        return False


def venv_python() -> str:
    python = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        print(f"처음 실행이라 전용 가상환경을 만듭니다: {VENV}", flush=True)
        subprocess.check_call([sys.executable, "-m", "venv", str(VENV)])
    if subprocess.call([str(python), "-c", CHECK], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL):
        print("필요한 패키지를 설치합니다. 몇 분 걸릴 수 있습니다.", flush=True)
        files = [x for r in REQUIREMENTS for x in ("-r", str(r))]
        subprocess.check_call([str(python), "-m", "pip", "install", "--disable-pip-version-check", "-q", *files])
    return str(python)


def main() -> int:
    if sys.version_info < (3, 10):
        print(f"[오류] Python 3.10 이상이 필요합니다 (지금 {sys.version.split()[0]}). https://www.python.org/downloads/")
        return 1
    os.chdir(HERE)  # .streamlit/config.toml 을 읽으려면 이 폴더에서 실행해야 한다
    python = sys.executable if installed_here() else venv_python()
    print(f"웹 화면을 시작합니다. 브라우저가 안 열리면 {URL} 로 접속하세요. 끄려면 Ctrl+C.", flush=True)
    try:
        return subprocess.call([python, "-m", "streamlit", "run", str(HERE / "webapp" / "app.py"), *sys.argv[1:]])
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
