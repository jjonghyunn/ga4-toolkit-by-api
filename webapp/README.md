# webapp  
<sub>2026-12-21  Jonghyun Park w/ Claude</sub>  

도구를 브라우저 화면에서 쓰는 웹 UI 입니다 (Streamlit). 기존 스크립트를 그대로 실행하므로 명령줄과 결과가 같습니다.

## 실행

| OS | 방법 |
|---|---|
| 윈도우 | `run_web.bat` 더블클릭 |
| 맥 | Finder 에서 `run_web.command` 더블클릭 |
| 공통 | `python run_web.py` (맥은 `python3 run_web.py`) |

브라우저가 안 열리면 http://localhost:8511 로 접속합니다. 끄려면 실행 창에서 Ctrl+C 를 누릅니다.

- **Python 3.10 이상**이 필요합니다. 맥 기본 `python3` 는 3.9 일 수 있습니다. `run_web.command` 가 3.10 이상을 찾고, 없으면 설치 방법을 알려 줍니다.
- 필요한 패키지가 없으면 처음 한 번 `~/.ga4-toolkit/venv` 에 가상환경을 만들어 설치합니다. 기존 파이썬 환경은 건드리지 않습니다.
- 맥에서 "확인되지 않은 개발자" 로 막히면 시스템 설정 → 개인정보 보호 및 보안에서 허용하거나, 터미널에서 `bash run_web.command` 를 실행합니다.
- 권한 오류가 나면 `chmod +x run_web.command` 를 한 번 실행합니다.

## 화면

| 화면 | 할 수 있는 일 |
|---|---|
| 설정 | 속성 ID 와 서비스 계정 JSON 경로 입력, 연결 확인 |
| 보고서 추출 | 표 편집, 요청 미리보기, 항목 조합 확인, 추출 |
| 잠재고객 만들기 | 조건 표 편집, 미리보기, 생성 |
| 잠재고객 목록 | 조회, 이름 검색 |
| 속성 설정 | 맞춤 측정기준, 맞춤 측정항목, 주요 이벤트 표 편집, 미리보기, 등록 |
| 결과 파일 | 결과 CSV 와 실행 기록 보기, CSV 내려받기 |

- 생성과 등록은 **미리보기가 성공하고 확인란을 체크해야** 할 수 있습니다. 그 뒤 표나 설정을 바꾸면 다시 잠깁니다.
- 미리보기나 실행을 누르면 화면의 표가 입력 CSV(`*_input.csv`)에 저장됩니다.
- 잠재고객 보관 처리는 복구할 수 없어 화면에 없습니다. 명령줄의 `ga4_audience_archive.py` 를 씁니다.

## 저장되는 것

- `webapp/local_settings.json`: 속성 ID 와 키 파일의 **경로**. 키 내용은 저장하지 않습니다.
- `webapp/_jobs/`: 실행 기록

둘 다 `.gitignore` 로 제외돼 있습니다. 화면은 이 컴퓨터에서만 열립니다 (`.streamlit/config.toml` 의 `address = "localhost"`). 로그인 기능이 없으니 다른 컴퓨터에 열지 마세요.

## 점검

```bash
python spec/webapp_spec.py
```
