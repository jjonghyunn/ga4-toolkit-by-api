# data_extract  
<sub>2026-12-21  Jonghyun Park w/ Claude</sub>  

`ga4_extract_data.py` 는 `reports_input.csv` 의 한 줄을 보고서 하나로 추출합니다. GA4 를 바꾸지 않습니다.

| 옵션 | 하는 일 |
|---|---|
| (없음) | 추출 |
| `--dry-run` | 보낼 요청만 출력. 인증 불필요 |
| `--check` | 측정기준과 측정항목을 같이 쓸 수 있는지 서버에 확인 |
| `--only 이름 …` | 지정한 `report_name` 만 실행 |

## 입력 CSV

| 컬럼 | 필수 | 내용 |
|---|---|---|
| `report_name` | O | 파일명에 쓰임. 글자, 숫자, `_`, `-` |
| `property_id` | | 비우면 `GA4_PROPERTY_ID`. 줄마다 다른 속성을 적을 수 있음 |
| `start_date`, `end_date` | O | `2026-11-01`, `today`, `yesterday`, `28daysAgo` |
| `dimensions` | | `\|` 로 구분, 9개까지 |
| `metrics` | O | `\|` 로 구분, 10개까지 |
| `filters` | | `필드 연산자 값` 을 `;` 로 구분. 모두 AND |
| `currency` | | 금액 환산 통화 (예: `USD`). 비우면 속성 기본 통화 |

필드 이름은 [API 측정기준과 측정항목 목록](https://developers.google.com/analytics/devguides/reporting/data/v1/api-schema)에 있습니다.

**조건 예:** `sessionMedium equals email; country in Germany|France; sessions >= 10`

- 연산자: `equals` `contains` `begins_with` `ends_with` `regex` `partial_regex` `in` `=` `<` `<=` `>` `>=` `between` `empty`, 앞에 `not_` 을 붙이면 부정
- `metrics` 에 있는 필드로 건 조건은 집계한 뒤에 적용됩니다.
- 값 안에는 `;` 를 쓸 수 없습니다.

## 출력

- `output/<report_name>_<property_id>_<시각>.csv`: 앞에 `property_id`, `start_date`, `end_date` 가 붙습니다.
- `output/_summary_<시각>.csv`: 보고서별 상태, 행 수, 경고, 통화, 시간대

상태가 `WARN` 이면 값을 쓰기 전에 이유를 확인하세요.

| 경고 | 뜻 |
|---|---|
| 샘플링된 결과 | 일부 데이터로 추정한 값 |
| 임계값 적용 | 사용자 식별을 막으려고 적은 행이 빠질 수 있음 |
| (other) 행 | 값 종류가 많아 일부가 묶임 |
| 행 수 불일치 | 받는 동안 데이터가 바뀌었을 수 있음. 다시 추출 |

사용자 수(`totalUsers` 등)는 행끼리 더하면 중복이 생깁니다. 전체 값은 측정기준을 줄여 따로 추출하세요.
