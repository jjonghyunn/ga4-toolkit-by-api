# property_setup  
<sub>2026-12-21  Jonghyun Park w/ Claude</sub>  

`ga4_property_setup.py` 는 `property_setup_input.csv` 로 맞춤 측정기준, 맞춤 측정항목, 주요 이벤트를 등록합니다.

- `--apply` 가 없으면 미리보기만 합니다.
- 이미 있는 항목은 건드리지 않습니다. CSV 와 설정이 다르면 표시만 합니다.

| 컬럼 | 내용 |
|---|---|
| `type` | `custom_dimension`, `custom_metric`, `key_event` |
| `name` | 이벤트 파라미터, 사용자 속성, 이벤트 이름 |
| `display_name` | 화면에 보일 이름 (비우면 `name`). `key_event` 는 안 씀 |
| `scope` | 측정기준은 `EVENT`(기본) `USER` `ITEM`, 측정항목은 `EVENT` |
| `measurement_unit` | 측정항목 단위: `STANDARD`(기본) `CURRENCY` `SECONDS` 등 |
| `restricted_type` | 단위가 `CURRENCY` 일 때 `COST_DATA` 또는 `REVENUE_DATA` |
| `counting_method` | 주요 이벤트: `ONCE_PER_EVENT`(기본) `ONCE_PER_SESSION` |
| `description` | 설명, 150자까지 |

`name` 과 `scope` 는 등록한 뒤 바꿀 수 없으니 미리보기에서 확인하세요.
