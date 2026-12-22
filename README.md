# GA4 Toolkit by API  
<sub>2026-12-21  Jonghyun Park w/ Claude</sub>  

GA4 잠재고객 일괄 생성, 보고서 추출, 맞춤 측정기준 등록을 CSV 로 처리하는 Python 도구 모음입니다. (Admin API / Data API)

> **테스트 범위**
> macOS(Apple Silicon, Python 3.12)에서 읽기 전용 OAuth 인증으로 실제 GA4 속성 3개의 보고서를 추출하고 CSV 내용을 확인했습니다. 웹 화면의 Admin API·Data API 연결과 잠재고객 목록 조회도 확인했습니다.
> 잠재고객 생성·보관과 속성 설정 변경은 모의 응답으로만 점검했습니다. 실제 GA4 속성에는 변경을 적용하지 않았습니다.

| 폴더 | 하는 일 | API | GA4 를 바꾸나 |
|---|---|---|---|
| [`audience_maker/`](audience_maker/README.md) | 잠재고객 일괄 생성, 목록 조회, 보관 처리 | Admin API v1alpha | 바꿈 (`--apply` 때만) |
| [`data_extract/`](data_extract/README.md) | 조건을 넣은 보고서 일괄 추출 → CSV | Data API v1beta | 읽기만 |
| [`property_setup/`](property_setup/README.md) | 맞춤 측정기준, 맞춤 측정항목, 주요 이벤트 일괄 등록 | Admin API v1beta | 바꿈 (`--apply` 때만) |

**[웹 화면](webapp/README.md)** 에서도 쓸 수 있습니다. 윈도우는 `run_web.bat`, 맥은 `run_web.command` 를 더블클릭합니다.

## 알아 둘 점

- **탐색(Exploration)의 세그먼트는 만들 수 없습니다.** 이를 만들거나 저장하는 공개 API 가 없습니다. 대신 잠재고객을 만들거나, 추출할 때 조건을 넣습니다.
- **잠재고객은 만든 시점부터 쌓입니다.** 과거 기간을 분석하려면 `data_extract` 에 조건을 넣는 쪽이 맞습니다.
- 잠재고객의 조건은 만든 뒤 바꿀 수 없습니다. 조건을 바꾸려면 새로 만들고 옛것을 보관 처리합니다.
- 잠재고객 API 는 알파 버전이라 구글이 형식을 바꿀 수 있습니다.

## 설치

Python 3.10 이상이 필요합니다.

```bash
pip install -r requirements.txt
```

## 인증

인증 파일과 토큰은 저장소 밖에 보관하세요. 예시 CSV에는 실제 속성 ID나 고객 데이터를 넣지 마세요. `*_example.csv` 파일은 Git에 포함됩니다.

1. Google Cloud 프로젝트에서 **Google Analytics Admin API** 와 **Google Analytics Data API** 를 켭니다.
2. 서비스 계정을 만들고 JSON 키를 내려받습니다. 키는 이 폴더 밖에 두세요.
3. GA4 **관리 → 속성 액세스 관리**에서 서비스 계정 이메일을 추가합니다. 추출만 하면 **뷰어**, 생성과 등록까지 하면 **편집자**입니다.
4. 환경변수를 지정합니다. 속성 ID 는 **관리 → 속성 세부정보**의 숫자입니다 (`G-` 로 시작하는 측정 ID 가 아닙니다).

```powershell
# PowerShell
$env:GOOGLE_APPLICATION_CREDENTIALS = "C:\path\to\your\service_account.json"
$env:GA4_PROPERTY_ID = "YOUR_PROPERTY_ID"
```

```bash
# macOS / Linux
export GOOGLE_APPLICATION_CREDENTIALS="/path/to/your/service_account.json"
export GA4_PROPERTY_ID="YOUR_PROPERTY_ID"
```

구글이 제공하는 GA4 데모 계정은 Data API 를 쓸 수 없습니다. 시험할 때는 본인이 편집 권한을 가진 속성을 쓰세요.

웹 화면을 쓰면 환경변수 대신 **설정** 화면에 입력해도 됩니다.

## 빠른 시작 (명령줄)

각 폴더의 `*_example.csv` 를 복사해 이름에서 `_example` 을 빼고 내용을 고칩니다. 실제 입력 CSV 와 `output/` 은 `.gitignore` 로 제외돼 있습니다.

```bash
# 1) 보고서 추출 (읽기만)
cd data_extract
python ga4_extract_data.py --dry-run
python ga4_extract_data.py

# 2) 잠재고객 만들기
cd ../audience_maker
python ga4_audience_create.py            # 미리보기
python ga4_audience_create.py --apply    # y 입력 후 생성

# 3) 맞춤 측정기준 등록
cd ../property_setup
python ga4_property_setup.py
python ga4_property_setup.py --apply
```

## 점검

```bash
python spec/offline_spec.py
python spec/webapp_spec.py    # 웹 화면
```

GA4 속성이나 인증 없이 돌아갑니다. 예시 CSV 로 만든 요청을 구글의 공개 API 명세와 대조하고, 미리보기에서 전송하지 않는지, 중복 생성을 막는지, 나눠 받은 행이 맞는지 확인합니다.

## 참고한 프로젝트

코드는 가져오지 않았고 방식만 참고했습니다. 목적이 다르면 이쪽이 더 맞을 수 있습니다.

| 프로젝트 | 이런 때 |
|---|---|
| [dlt google_analytics](https://github.com/dlt-hub/verified-sources/tree/master/sources/google_analytics) | GA4 데이터를 정기적으로 DB 에 쌓을 때 |
| [ga4-reporting-automation](https://github.com/damondrc/ga4-reporting-automation) | GitHub Actions 로 주간 보고서를 만들 때 |
| [ga4-bigquery-backfill](https://github.com/ctrl-digital/ga4-bigquery-backfill) | 과거 집계 데이터를 BigQuery 에 넣을 때 |
| [310-GA4-BigQuery-Integration](https://github.com/createit-dev/310-GA4-BigQuery-Integration) | CSV 와 BigQuery 저장 예제가 필요할 때 |
| [gapandas4](https://github.com/practical-data-science/gapandas4) | 결과를 바로 pandas DataFrame 으로 받을 때 |

## 저작자 및 라이선스

Copyright © 2026 Jonghyun Park ([@jjonghyunn](https://github.com/jjonghyunn))

이 프로젝트는 [MIT 라이선스](LICENSE)로 배포합니다. 소프트웨어의 사본이나 상당 부분을 배포할 때는 저작권 표시와 허가 문구를 함께 포함하세요.
