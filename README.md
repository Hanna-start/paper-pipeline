# paper-pipeline

> 키워드만 주면 여러 학술 데이터베이스에서 논문을 자동으로 **수집 · 중복제거 · 분류**해 주는 "자동 사서" 파이프라인.
> A config-driven pipeline that collects, de-duplicates, and classifies academic papers from multiple open scholarly APIs.

[Claude Code](https://claude.com/claude-code)로 만든 개인 학습용 프로젝트입니다.
전체 설계 · 데이터 흐름 · 연혁 · 용어집은 **[프로젝트_안내서.md](프로젝트_안내서.md)** 를 보세요(설계 배경까지 쉽게 풀어쓴 상세 안내서).

---

## 무엇을 하나

검색어 목록을 주면:
1. 여러 학술 DB에서 검색 (목표 건수까지 페이지네이션)
2. 이미 받은 논문은 건너뜀 — `state.db` 기반 중복제거
3. 신뢰도 태깅(철회 · 프리프린트 · 인용 수) + 문제 논문 격리
4. 받을 수 있는 형태로 저장 — 본문(md) / PDF / 초록

## 수집 소스 (모두 무료, ScienceON만 API 키 필요)

| 소스 | 분야 | 키 |
|---|---|---|
| Europe PMC | 생의학 종합 | 불필요 |
| PubMed | 의학 | 불필요 |
| arXiv | CS · 물리 프리프린트 | 불필요 |
| OpenAlex | 다분야(경영 · 사회과학 · CS 등) | 불필요 |
| ScienceON (KISTI) | 국내 학술 | **필요** |

## 설치

```bash
pip install -r requirements.txt   # 의존성: requests, pycryptodome
```

## 사용법

```bash
python run.py                        # 기본값: config.json
python run.py config_attention.json  # 다른 주제 config
```

## 설정 — config 파일 1개 = 주제 1개

```jsonc
{
  "email": "",                  // API 예의용 연락처. 비워 두면 환경변수 CONTACT_EMAIL 사용
  "max_results": 100,            // 검색어 1개당 목표 수집 건수(모든 소스 공통)
  "outputs_dir": "outputs",      // 결과물 폴더(아웃풋 박스)
  "state_db": "state.db",        // 중복방지 DB 파일
  "queries": {                   // 소스 → 주제그룹 → 검색어 목록 (3단 구조)
    "europepmc": { "그룹명": ["검색어1", "검색어2"] },
    "scienceon": { "그룹명": ["한국어 검색어"] }
  }
}
```

새 주제는 **config 파일 1개만 새로 만들면** 됩니다(전용 `outputs_dir` · `state_db` 지정). 실행기는 하나(`run.py`)로 공용.

## ScienceON 자격증명 (선택)

ScienceON을 쓰려면 [KISTI ScienceON](https://scienceon.kisti.re.kr/por/api/intro/about.do)에서 Open API를 신청한 뒤:

```bash
cp secrets.txt.example secrets.txt   # 그리고 발급받은 값 입력
```

`secrets.txt`는 `.gitignore`로 제외되어 **절대 커밋되지 않습니다.** 나머지 4개 소스는 키 없이 동작합니다.

## 핵심 개념

- **`state.db` = 중복방지 권위.** 결과 파일을 옮기거나 지워도 재수집하지 않습니다. **이 DB만은 삭제 금지.**
- **아웃풋 박스.** `outputs/`는 임시 수집함입니다 — 모은 뒤 다른 폴더로 옮겨 보관하는 워크플로.
- **멀티토픽 격리.** 주제마다 별도 config + `outputs_dir` + `state_db`로 완전히 분리됩니다.

## 폴더 구조

```
run.py                 # 실행기 (python run.py [config])
pipeline.py            # 코어: 검색(EuropePMC)·중복제거·분류·태깅·격리·저장
sources.py             # 어댑터: PubMed·arXiv·ScienceON·OpenAlex (공통 형식으로 정규화)
scienceon_crypto.py    # ScienceON 토큰용 AES-256 암호화
config*.json           # 주제별 설정(검색어)
secrets.txt.example    # 자격증명 양식 → secrets.txt로 복사
프로젝트_안내서.md       # 설계·흐름을 쉽게 풀어쓴 종합 안내서
docs/, CLAUDE.md, CONTEXT.md
```

## ⚠️ 이 저장소에 없는 것 (의도적)

도구 **코드만** 공개합니다. 다음은 개인정보 · 저작권 보호를 위해 제외됩니다(`.gitignore`):
수집한 논문(`outputs/`) · 개인 중복방지 DB(`state.db`) · 자격증명(`secrets.txt`) · KISTI 참고자료(`reference/`).

## 라이선스 / 크레딧

- [MIT License](LICENSE)
- ScienceON 연동(`scienceon_crypto.py`)은 **KISTI 공식 Python 샘플의 `AES256Util`을 참고**해 재작성했습니다(알고리즘 동일, 디버그·경로 의존 제거).
