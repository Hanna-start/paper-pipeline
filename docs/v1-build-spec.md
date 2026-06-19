# v1 Build Spec (archived)

> 빌드 완료 시점에 루트 `CLAUDE.md`의 BLOCK B를 이리로 박제했다.
> v2(스케줄링·국내소스 등) 작업 시 "범위 밖" 제약이 재작업을 막지 않도록 분리 보관한다.
> 구현체: `pipeline.py` + `config.json` + `state.db` + `outputs/`.

---

## 운영 규칙 (이 순서를 어기지 말 것)

1. **단계를 건너뛰지 말 것.** 아래 구축 순서를 1번부터 차례로.
2. **각 단계의 완료 기준을 통과하기 전에 다음 단계로 가지 말 것.**
3. **한 번에 전체를 통으로 구현하지 말 것.** 한 단계씩, 동작 확인 후 다음.
4. **"범위 밖" 항목은 먼저 묻지 말고 손대지 말 것.**

## 목표

Europe PMC에서 키워드로 논문을 찾아, 본문/PDF/초록으로 분류해 폴더에 떨구고, 신뢰도 메타데이터를 태깅하며, 신뢰도 문제가 있는 논문은 격리한다. 요약·옵시디언 적재, 내용 기반 선별, PDF→md 변환은 범위 밖.

## 역할 분리

- **이 파이프라인:** 논문 수집 → 형식별 분류·저장 → 신뢰도 태깅 → 문제 논문 격리. 여기까지.
- **사용자의 PDF→md 프로젝트:** `outputs/pdf/`를 입력으로 받아 변환. 폴더로만 느슨하게 연결, 자동 호출 안 함.
- **옵시디언 + 사용자:** 출력 폴더를 읽어 적재하고, 내용을 보며 필요/불필요를 골라냄. 파이프라인 범위 밖.

## 소스

Europe PMC REST API 단일. 인증·키 발급 불필요. 호출 시 식별용 이메일 파라미터 동봉(config 보관).

## 출력 분기 규칙

- 오픈액세스 본문 XML(JATS) 있음 → md 변환 → `outputs/md/`
- PDF만 있음 → PDF 원본 다운로드 → `outputs/pdf/`
- 본문 못 가져옴(유료 등) → 초록만 md → `outputs/abstracts/`
- "오픈액세스 표시"인데 XML 호출이 비면 → 초록 md로 폴백

## 신뢰도 태깅

받아온 논문마다 메타데이터에서 신뢰도 정보를 추출해 기록. **거르지 않고 태그만 단다 — 내용 판단은 옵시에서 사용자가.**

- 항목: retraction 여부, 프리프린트 플래그(정식 저널 vs medRxiv·bioRxiv 등), 피인용 수, 저널명·소스 타입
- 위치: md/초록은 프런트매터(`retracted:`, `preprint:`, `citations:`, `journal:`, `source_type:`). PDF는 동반 메타 파일 또는 파일명(구현 단계 결정)
- 원칙: Europe PMC 메타데이터에 있는 건 다 박고, 없는 필드(예: 피인용)는 공란. 채우려고 다른 API 추가하지 않음(보강은 v2)

## 격리(quarantine)

신뢰도 문제가 명확한 논문은 일반 출력 폴더 대신 격리 폴더로 보내고 **사유를 기록**한다. 삭제하지 않음 — 사용자가 사후에 확인 가능.

- 격리 대상: retracted 논문, 식별자(DOI/PMID) 해석 실패 등 신뢰성 결함
- 위치: `outputs/quarantine/`, 각 항목에 격리 사유를 메타로 남김
- 프리프린트·낮은 피인용은 격리 아님 — 태그만 달고 정상 폴더로(판단은 사용자 몫)

## 상태 관리

처리한 논문 ID(DOI/Europe PMC ID)를 SQLite(`state.db`)에 기록, 매 실행 시 신규만 처리(중복 수집 방지).

## 실행

수동 CLI. 키워드는 config 설정값. 스케줄링·자동 alert은 v2.

## 폴더 구조

```
migraine-paper-pipeline/
├── outputs/
│   ├── md/           # XML→md 본문
│   ├── pdf/          # PDF 원본 (PDF→md 프로젝트 입력)
│   ├── abstracts/    # 초록만 md
│   └── quarantine/   # 신뢰성 결함 논문 + 사유
├── state.db          # 처리 기록 (SQLite)
├── config            # 키워드, 이메일, 경로
└── (코드)
```

## 구축 순서 (통으로 짜지 말 것. 단계별, 완료 기준 충족 후 다음)

1. **검색** — Europe PMC 키워드 질의 → 메타데이터+ID 목록.
   *완료: 키워드로 N건이 콘솔에 찍힘*
2. **상태 저장** — 처리 ID를 SQLite 기록, 신규만 거름.
   *완료: 2회차 실행 시 중복 안 잡힘*
3. **본문 가용성 판정** — XML 있음 / PDF만 / 없음 분기.
   *완료: 샘플이 셋으로 정확히 갈림*
4. **형식별 저장** — md·PDF·초록 각 폴더로.
   *완료: 세 폴더에 파일이 알맞게 떨어짐*
5. **신뢰도 태깅** — retraction·프리프린트·피인용·저널 정보 추출해 기록.
   *완료: 신뢰도 필드가 정확히 박히고, 없는 건 공란*
6. **격리 처리** — retracted·식별자 결함 논문을 사유와 함께 `quarantine/`로.
   *완료: 문제 논문이 격리되고 사유가 남음*

## 범위 밖 (명시적으로 안 함)

- 요약/추출, 옵시디언 적재
- **적재 후 내용 기반 선별(필요/불필요 골라내기)** — 옵시디언에서 사용자가 수행. 수동/AI보조 여부는 파이프라인 가동 후 결정, 지금 닫지 않음
- PDF→md 변환
- 자동 스케줄링·alert
- 국내 소스(KCI·국회도서관)
- 피인용 보강용 추가 API
- 승인 게이트(분야 지식 전제라 현 단계 부적합)

## 비자명한 주의

- XML→md 변환에서 표·수식·참고문헌 깨질 수 있음. v1은 "본문 텍스트 읽히는 수준" 목표.
- 피인용·retraction이 Europe PMC 한 곳에서 다 깔끔히 안 나올 수 있음 → 있는 것만 기록, 없으면 공란.
- 새 분야 진입 시: 키워드에 review/survey를 우선 거는 게 "좋은 재료부터 쌓기"에 유리(적용은 사용자 선택).

---

## 구현 시 확정한 사항 (스펙 → 코드 매핑)

빌드 중 결정·검증한, 스펙에 없던 구체값:

- **빌드 위치**: 중첩 `migraine-paper-pipeline/` 대신 프로젝트 루트(`pipeline/`)에 바로 구현.
- **config 형식**: `config.json` (커스텀 파서 회피). 키: `query`, `email`, `page_size`, `outputs_dir`, `state_db`.
- **검색 엔드포인트**: `/search?resultType=core` — DOI·PMID·journal·`citedByCount`·`pubTypeList`·`fullTextUrlList`·`inEPMC`·`pmcid` 한 번에 수신.
- **본문 XML 엔드포인트**: `/{pmcid}/fullTextXML` (소스 경로 세그먼트 없음). `pmcid` 있고 `inEPMC=="Y"`일 때만 시도.
- **PDF 엔드포인트**: `fullTextUrlList`의 OA/Free pdf URL + (pmcid 있으면) `https://europepmc.org/articles/{pmcid}?pdf=render`. `Content-Type: application/pdf` 확인 후 저장.
- **분기 순서**: XML(md) → 실패 시 PDF(pdf) → 실패 시 초록(abstract). 셋 다 못 얻으면 초록 폴백.
- **dedup 키**: `doi:{doi}` 있으면 우선, 없으면 `epmc:{source}:{id}`.
- **retracted 판정**: `pubTypeList`에 "retract" 포함(대소문자 무시) → 격리.
- **프리프린트 판정**: `source=="PPR"` 또는 저널명에 medRxiv/bioRxiv/Research Square/preprint/SSRN 포함 → 태그만(격리 아님).
- **식별자 결함 격리**: DOI·PMID·PMCID **모두** 없을 때.
- **PDF 메타 위치**: 동반 사이드카 `{name}.pdf.meta.json` (신뢰도 필드 포함).
- **격리 산출물**: `quarantine/{name}.md` — 프런트매터에 `quarantine_reason:` + 본문에 사유 배너 + 초록.

---

## 빌드 완료 후 처리 (생애주기) — 이미 수행됨

1. **BLOCK B 전체**를 이 파일(`docs/v1-build-spec.md`)로 이동(박제). ✅
2. 루트 `CLAUDE.md`에는 **BLOCK A만** 남긴다. ✅
3. 이유: BLOCK A(코딩 규칙)는 유지보수에 계속 유효하지만, BLOCK B(범위 제약)는 v2 재작업을 막는 방해물이 된다.
