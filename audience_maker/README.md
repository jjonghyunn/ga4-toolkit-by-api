# audience_maker  
<sub>2026-12-21  Jonghyun Park w/ Claude</sub>  

| 파일 | 하는 일 |
|---|---|
| `ga4_audience_create.py` | `audiences_input.csv` → 잠재고객 일괄 생성 |
| `ga4_audience_list.py` | 속성의 잠재고객 목록과 조건을 CSV 로 저장 |
| `ga4_audience_archive.py` | ID 로 지정한 잠재고객 보관 처리 (**복구 불가**) |

- 생성과 보관은 `--apply` 가 없으면 미리보기만 합니다.
- 같은 이름이 이미 있으면 만들지 않습니다. 조건이 다르면 표시만 합니다.
- 생성은 자동으로 다시 시도하지 않습니다. 응답이 끊겨 `UNKNOWN` 이 나오면 목록을 먼저 확인하세요.

## 입력 CSV

한 줄이 조건 하나입니다. 같은 `audience_name` 끼리 묶입니다. 예시는 `audiences_input_example.csv` 입니다.

| 컬럼 | 필수 | 내용 |
|---|---|---|
| `audience_name` | O | 잠재고객 이름 |
| `description` | | 비우면 이름을 씀. 한 줄에만 적어도 됨 |
| `duration_days` | | 유지 기간, 1 이상 540 이하 (기본 30) |
| `exclusion` | | EXCLUDE 조건이 있을 때 `TEMPORARILY`(기본) 또는 `PERMANENTLY` |
| `clause` | | 조건 묶음 번호 (기본 1) |
| `clause_type` | | `INCLUDE`(기본) 또는 `EXCLUDE` |
| `scope` | | `EVENT` 같은 이벤트 / `SESSION` 같은 세션 / `USER` 모든 세션 (기본) |
| `group` | | OR 묶음 번호 (기본 1) |
| `field` | O | API 필드 이름 (예: `country`, `sessionMedium`). 이벤트는 `event` |
| `op`, `value` | O | 아래 표 |

**묶는 규칙:** 같은 `group` 은 OR, 다른 `group` 은 AND, 다른 `clause` 도 AND.

| `op` | `value` 예 |
|---|---|
| `equals` `contains` `begins_with` `ends_with` `regex` | `email` |
| `in` | `Germany\|France` |
| `=` `<` `>` | `10` |
| `between` | `1\|10` |
| `empty` | (비움) |
| 앞에 `not_` | `not_contains`, `not_in` 처럼 부정 |

`event` 는 `equals` 만 됩니다. 특정 이벤트를 한 사용자를 빼려면 `EXCLUDE` 를 씁니다.

## 아직 안 되는 것

순서 조건(A 다음 B), 이벤트 파라미터 조건, 잠재고객 가입 이벤트, 이름과 설명 수정.
