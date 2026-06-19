# Pipeline Project Context

이 문서는 파이프라인 프로젝트의 현재 상태와 히스토리를 요약하여, 다음 작업(또는 새로운 세션) 시 맥락을 즉시 파악하고 중복된 대화를 방지하기 위해 작성되었습니다.

## 1. 프로젝트 개요
- **목적**: 여러 주제(편두통·주의/인지 등)의 논문 데이터를 다수의 학술 API로부터 자동 수집, 중복 제거, 태깅하여 통합 관리하는 데이터 파이프라인. **편두통 전용이 아닌 멀티토픽 수집기**.
- **수집처(Sources)**:
  - Europe PMC (통합 DB)
  - PubMed (의학 전문)
  - arXiv (AI/ML 전문 Preprint)
  - **ScienceON** (국내학술논문 및 KISTI 제공 데이터)
  - **OpenAlex** (다분야 통합 — 경영·사회과학·CS 등 비생의학 보강, 무키, 2026-06-19 추가)

## 2. 현재 아키텍처 및 핵심 파일
- `config.json`: 각 수집처별 검색 키워드(그룹화) 및 `max_results`(쿼리당 수집 목표 건수, 모든 소스 공통) 등을 설정하는 중앙 설정 파일.
- `sources.py`: 각 API별 검색 및 데이터 규격화(`_epmc_shape`) 로직.
- `scienceon_crypto.py`: ScienceON 토큰 발급용 AES 암호화 헬퍼(KISTI 알고리즘과 바이트 동일). 과거 `scienceon_sample`의 `AES256Util`을 동적 import하던 것을 대체(디버그 print·한글경로 의존 제거).
- `pipeline.py`: 수집된 데이터의 DOI/PMID 기반 중복 제거(sqlite3 `state.db` 활용), AI 기반 태깅, 그리고 markdown/json 파일로 저장하는 핵심 파이프라인 로직.
- `run.py`: 설정 파일을 읽어 각 소스(EPMC/PubMed/arXiv/ScienceON/OpenAlex)를 **순차 실행**하는 중앙 실행기. **`python run.py [config경로]`로 토픽 선택**(인자 생략 시 `config.json`, 2026-06-19 인자화). 소스 간 병렬은 없음. 유일한 동시성은 `pipeline.process_records`의 `ThreadPoolExecutor(max_workers=5)`로 **한 쿼리 내 레코드 단위**에서만 적용되며, DB 쓰기(`mark_seen`)는 메인 스레드에서 직렬화됨.
- **멀티토픽 구조**(2026-06-19): 주제마다 별도 config(자체 `outputs_dir`+`state_db`)로 완전 격리. 편두통=`config.json`(4소스)/`outputs/`/`state.db`, 주의·인지(HCI)=`config_attention.json`(5소스, OpenAlex 포함)/`outputs_attention/`/`state_attention.db`. 실행기는 하나(`run.py`) 공용 — `run_attention.py` 같은 복제 러너는 제거됨.
- `프로젝트_안내서.md`: **비개발자용 종합 안내서**(구조·설계·데이터흐름·연혁·용어집).
- `secrets.txt`: ScienceON API 등 보안이 필요한 키(MAC Address, Client ID, API Key)를 저장하는 파일.
- `reference/`: 런타임 비의존 참고자료(ScienceON API 매뉴얼 `.docx`, 공식 샘플 `scienceon_sample/`, 샘플 zip). 코드는 여기서 import하지 않음.

### 수집 워크플로우 (아웃풋 박스 → 외부 이동 → 중복방지)

- `outputs/{md,pdf,pdf_meta,abstracts,quarantine}/`는 **임시 수집함("아웃풋 박스")**. 매 실행 시 `ensure_dirs`가 자동 생성.
- 사용자는 수집된 파일을 **프로젝트 밖 다른 폴더로 전부 옮겨** 보관한다.
- **중복방지는 `state.db`가 권위** — `is_seen()`은 파일 존재가 아니라 DB의 `processed` 키(DOI 우선, 없으면 `source:id`)만 본다. 따라서 박스를 비우거나 파일을 옮겨도 **이미 수집한 논문은 재수집되지 않고**, 재실행은 **신규 논문만** 가져온다.

## 3. 핵심 히스토리 및 주의사항 (Troubleshooting)
- **보안 프로그램 충돌 이슈**: 초기에 API Key 저장을 위해 `.env` 파일을 생성하였으나, 사용자의 PC 환경(AnySign4PC 등 공공/은행 보안 프로그램)이 `.env` 확장자를 인증서로 오인하여 접근을 차단하고 비밀번호를 요구하는 현상이 발생함.
- **해결책**: `.env` 대신 일반 텍스트 파일인 **`secrets.txt`**를 생성하여 환경 변수 역할을 대신하도록 구조를 수정함. (절대 다시 `.env` 파일로 되돌리지 말 것)

## 4. ScienceON API 연동 요약
- **인증 방식**: `secrets.txt`의 정보를 읽어와 `scienceon_crypto.encrypt_accounts()`(KISTI 알고리즘과 바이트 동일: AES-256-CBC·고정IV·PKCS7·urlsafe base64)로 암호화한 뒤 토큰을 발급받음. (과거 `reference/scienceon_sample`의 `AES256Util` 동적 import 방식을 대체 — 디버그 print·한글경로 의존 제거.)
- **API 제한 (매뉴얼 v2.4 확인)**: `rowCount` 요청당 최대 **100건**(기본 10), `curPage`(기본 1)로 페이지 이동하되 **`curPage × rowCount < 10,000`**(심층 페이징 약 9,900건 상한). 데이터를 대량 자동 수집해 게이트웨이에 과부하를 주면 이용이 제한될 수 있어, 페이지 간 짧은 지연(`time.sleep`)을 둠.
- **페이지네이션 (구현됨, 2026-06-17)**: `sources.py`의 `scienceon_search`가 `curPage`를 1부터 증가시키며 `rowCount=100`(요청당 최대)으로 반복 호출, `config.json`의 `max_results`(기본 100)에 도달하거나 결과가 소진될 때까지 수집. 토큰은 페이지 간 재사용. PubMed(efetch 청크)·arXiv(`start` 오프셋, 3초 간격)·EPMC(`cursorMark`)도 **동일하게 `max_results`까지** 페이지네이션함 — 국내·해외 비중을 같은 목표치로 통일(별도 `page_size` 없음).

## 5. 다음 작업 시 권장 사항 (To-Do)
1. **신규 소스 후보**: 피인용 보강용 Semantic Scholar, 추가 국내소스(KCI 등). `_epmc_shape` 규격만 맞추면 파이프라인 재사용. (OpenAlex는 2026-06-19 구현완료 → 완료됨 참고)
2. **남은 저우선 코드 정리(감사 잔여)**: `yaml_val` float 처리, `fetch_xml` content-type 체크, `jats_to_md` 표/리스트셀 누락, `run.py` `db.close()` try/finally — 모두 단일사용자 도구라 영향 낮음, 여유 시.
3. **ScienceON 0건 키워드 대안 검토**: 2026-06-19 A~F 수집에서 전조 시상하부·두통 일기 앱·편두통 웨어러블·트립탄 과용·단기 예방요법 두통·한국 편두통 역학·CGRP 항체 급여·만성편두통 산정특례·폐경 편두통·폐경 호르몬요법 편두통·삼차신경경부복합체가 0건 → 국내 코퍼스 표현에 맞는 대안 키워드(띄어쓰기/동의어) 검토 여지.

### 완료됨

- **견고성 보강(엣지케이스 2건)**(2026-06-19): 외부 코드 검토(다른 AI) 반영. ① `slug()` 파일명 안전망 — 식별자(예: 레거시 SICI DOI `10.1002/…41:4<670::…>`)의 Windows 금지문자(`< > : " \ | ? *`)를 `_`로 치환. 없으면 저장 시 `OSError`→`process()` 예외→`mark_seen` 누락→매 실행 재수집·재실패 무한루프(조용한 누락). 실데이터에 해당 DOI 7건 확인(PMID 동반이라 우연히 무사했고 OpenAlex 추가로 위험↑). ② `yaml_val()` — YAML 출력값의 모든 공백(줄바꿈 포함)을 한 칸으로 접어 제목/저자의 `\n`이 frontmatter(특히 Obsidian) 깨뜨리는 것 방지. `yaml_val`은 `frontmatter` 전용이라 초록 본문 문단은 보존(외과적). end-to-end 검증 통과. (잔여: 본문 H1 제목은 (b) 범위 밖 — 미세 표시 이슈만 남음.)
- **러너 인자화 + OpenAlex 어댑터**(2026-06-19, 구조 점검 두 병목 해소): ① `run.py main()`이 `sys.argv[1]`로 config 경로 수신(`load_config(path)`, 기본 `config.json`) → 토픽마다 복제 러너 불필요, `run_attention.py` 삭제. ② `sources.openalex_search` 추가(다분야·무키·cursor 200/p·역색인 초록 복원·DOI 교차dedup), 정밀모드 `filter=title_and_abstract.search:`로 ML/생물 충돌 차단; `identifier_defect()`가 OpenAlex도 ScienceON처럼 예외. 주의·인지에 OpenAlex 622신규(`state_attention.db` 2,829).
- **멀티토픽 확장**(2026-06-19): "편두통 전용 아님" 확정 — 주제별 config+격리저장소 패턴. 주의·인지(HCI)를 `config_attention.json`/`outputs_attention/`/`state_attention.db`로 격리 수집(편두통 dedup·출력과 안 섞임). 비생의학 키워드는 EPMC/PubMed에서 용어충돌(attention=ML·residue=단백질·agents=약물) → 도메인 스코핑 필수, arXiv가 HCI 최강.
- **전체 A~F 수집 실행**(2026-06-19, 옛 To-Do #1 해소): `max_results=100`으로 4소스 전체 `python run.py` 첫 수집 완료. 신규 EPMC 1,736·PubMed 1,056·arXiv 1·ScienceON 156 = 총 2,949건, `state.db` 3,466건, 격리 0. 주의: 전체 실행은 본문 다운로드(EPMC 전문 XML·PDF `timeout=90s`, `max_workers=5`)로 수십분~시간 단위·중단 위험 → 무인 백그라운드 권장, 중단 시 `state.db` 기반 **소스단위 타깃 재개**로 복구(이번엔 ScienceON만 임시 러너로 재개해 286검색·156신규로 마무리).
- **ScienceON 키워드 구체화**(2026-06-17 기획 → 2026-06-19 적용, 옛 To-Do #2 해소): 포괄 키워드("편두통"/"턱관절 편두통")에서 A~F 6카테고리 한글 키워드 그룹으로 확장. `config.json`의 `scienceon`이 7그룹(국내학술 + ⭐A~F). EPMC/PubMed에는 동일 카테고리의 영어 키워드, ScienceON에는 한글 키워드를 매핑(기존 그룹 유지 + 신규 추가).
- **페이지네이션**(2026-06-17): 전 소스 `max_results`까지 — 위 4번 항목 참조. (옛 "첫 페이지만" 한계 해소.)
- **ScienceON 격리 해소**(2026-06-17): `identifier_defect()`가 `source=='ScienceON'`+`id` 있으면 결함 아님 → DOI 없는 국내논문도 `abstracts/`로 수집(dedup 키 `epmc:ScienceON:{id}` 유지). 기존 격리 22건 재처리 완료.
- **파일 정리**(2026-06-17): 참고자료 `reference/`로 이동, 손상 덤프·스크래치·캐시 삭제. `scienceon_crypto.py` 도입.
