#!/bin/bash
# run_web.command
# 2026-12-21  Jonghyun Park w/ Claude
# 맥용 웹 화면 런처 (Finder 에서 더블클릭). 윈도우는 run_web.bat 을 쓴다.
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

# 맥 기본 python3 는 3.9 라서, 3.10 이상인 것을 찾는다
PY=""
for p in python3 python3.14 python3.13 python3.12 python3.11 python3.10 python; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
    PY="$p"
    break
  fi
done
if [ -z "$PY" ]; then
  echo "[오류] Python 3.10 이상을 찾지 못했습니다."
  echo "       https://www.python.org/downloads/ 에서 설치하거나  brew install python  을 실행하세요."
  read -r -p "엔터를 누르면 닫습니다..." _
  exit 1
fi

"$PY" run_web.py "$@"
CODE=$?
[ -t 0 ] && read -r -p "웹 화면이 종료됐습니다. 엔터를 누르면 닫습니다..." _
exit $CODE
