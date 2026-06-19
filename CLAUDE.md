# CLAUDE.md

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

---

# BLOCK A — General Coding Rules (keep after build)

> 이 블록은 "어떻게 코딩할지"의 범용 규칙이다. 빌드가 끝난 뒤에도 유지보수/v2 작업에 그대로 유효하므로 상주시킨다.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.

---

# Project status

v1 빌드 완료, 이후 v2로 멀티소스 확장. v1 명세(BLOCK B)는 `docs/v1-build-spec.md`로 박제 이동했다 (생애주기 규칙대로 루트에서는 제거). 상세 현황·히스토리는 `CONTEXT.md` 참고.

- 오케스트레이터: `run.py` (`config.json`을 읽어 소스별 순차 실행)
- 코어 라이브러리: `pipeline.py` (중복제거·분류·태깅·격리; `state.db`가 dedup 권위)
- 소스 어댑터: `sources.py` — Europe PMC / PubMed / arXiv / ScienceON(국내, `secrets.txt`+`scienceon_sample/AES256Util` 필요)
- 설정: `config.json` (소스별 키워드, `max_results` — 모든 소스 공통 목표치), 자격증명: `secrets.txt`
- 출력: `outputs/{md,pdf,pdf_meta,abstracts,quarantine}/`
- 실행: `python run.py` — config의 키워드로 신규 논문만 수집·분류·태깅·격리
- 의존성: `requirements.txt` (`requests`, `pycryptodome`)
