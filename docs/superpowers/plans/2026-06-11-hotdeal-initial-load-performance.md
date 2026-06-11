# Hotdeal Initial Load Performance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 추가 인프라 없이 `/hotdeal` 초기 키워드 목록 로딩에서 큰 병목인 외부 대용량 로고와 분리된 초기 API 요청을 줄인다.

**Architecture:** 기존 `/me`, `/sites`, `/keywords` API 의미와 응답은 유지하고, `/hotdeal` 화면만 사용할 인증형 초기 데이터 API를 새로 추가한다. Supabase 외부 로고는 픽셀 품질을 유지하는 lossless 정적 자산으로 앱 `static/assets/`에 포함하고, Cloudflare Pages용 `_headers`로 versioned asset 장기 캐시를 가능하게 한다.

**Tech Stack:** FastAPI, Pydantic, pytest, 정적 HTML/JS/CSS, Cloudflare Pages headers.

---

### Task 1: Hotdeal Bootstrap API

**Files:**
- Modify: `app/src/domain/hotdeal/schemas.py`
- Modify: `app/src/domain/hotdeal/v1/router.py`
- Test: `tests/domain/hotdeal/v1/test_hotdeal_v1_router.py`

- [ ] **Step 1: Write the failing API test**

Add a test that proves one authenticated call returns the same three data groups currently loaded through `/me`, `/sites`, and `/keywords`.

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run pytest tests/domain/hotdeal/v1/test_hotdeal_v1_router.py::test_get_hotdeal_bootstrap_returns_user_sites_and_keywords -q`

Expected: FAIL with `404 Not Found`.

- [ ] **Step 3: Implement the minimal endpoint**

Add `HotdealBootstrapResponse` containing `user: UserResponse`, `sites: list[SiteInfo]`, and `keywords: list[KeywordResponse]`. Add `GET /api/hotdeal/v1/bootstrap` with `registered_user`, `get_user_info`, `get_site_info_list`, and `view_users_keywords`.

- [ ] **Step 4: Run the focused API test**

Run: `poetry run pytest tests/domain/hotdeal/v1/test_hotdeal_v1_router.py::test_get_hotdeal_bootstrap_returns_user_sites_and_keywords -q`

Expected: PASS.

### Task 2: Frontend Initial Request Collapse

**Files:**
- Modify: `static/js/auth.js`
- Modify: `static/js/keyword_manager.js`
- Modify: `static/hotdeal.html`
- Test: `tests/domain/user/v1/test_auth_page_ux.py`

- [ ] **Step 1: Write failing static contract tests**

Add tests proving `/hotdeal` uses the bootstrap endpoint and no longer starts `/me`, `/sites`, and `/keywords` as separate initial requests.

- [ ] **Step 2: Run tests to verify they fail**

Run: `poetry run pytest tests/domain/user/v1/test_auth_page_ux.py::test_hotdeal_page_uses_bootstrap_initializer tests/domain/user/v1/test_auth_page_ux.py::test_keyword_manager_accepts_bootstrap_data_without_initial_sites_request -q`

Expected: FAIL because bootstrap helper and initializer contract do not exist.

- [ ] **Step 3: Implement frontend changes**

Add `getHotdealBootstrap()` to `static/js/auth.js`, make `initKeywordManager(initialData = null)` render existing data without calling `loadSites()` and `loadKeywords()`, and update `static/hotdeal.html` to call the bootstrap path once.

- [ ] **Step 4: Run focused frontend contract tests**

Run: `poetry run pytest tests/domain/user/v1/test_auth_page_ux.py -q`

Expected: PASS.

### Task 3: Logo Static Asset and Cache Policy

**Files:**
- Create: `static/assets/tuum-logo.c2279347.lossless.webp`
- Create: `static/_headers`
- Modify: `static/hotdeal.html`
- Modify: `static/admin.html`
- Test: `tests/domain/user/v1/test_auth_page_ux.py`

- [ ] **Step 1: Write failing static asset tests**

Add tests verifying the page no longer depends on the Supabase logo URL and that immutable cache headers target versioned assets.

- [ ] **Step 2: Run tests to verify they fail**

Run: `poetry run pytest tests/domain/user/v1/test_auth_page_ux.py::test_hotdeal_and_admin_use_local_logo_asset tests/domain/user/v1/test_auth_page_ux.py::test_static_headers_enable_long_cache_for_versioned_assets -q`

Expected: FAIL because local logo and `_headers` do not exist.

- [ ] **Step 3: Create lossless logo asset and wire HTML**

Download the current Supabase PNG, convert it with lossless WebP, verify the rendered dimensions and visual match, and reference `/assets/tuum-logo.c2279347.lossless.webp` in the navigation images.

- [ ] **Step 4: Add cache headers**

Add Cloudflare Pages headers:

```text
/assets/*
  Cache-Control: public, max-age=31536000, immutable

/*.html
  Cache-Control: no-cache

/
  Cache-Control: no-cache
```

- [ ] **Step 5: Run focused static tests**

Run: `poetry run pytest tests/domain/user/v1/test_auth_page_ux.py -q`

Expected: PASS.

### Task 4: Measurement and Full Verification

**Files:**
- Create: `docs/performance/hotdeal-initial-load-2026-06-11.md`

- [ ] **Step 1: Measure baseline**

Run a local server on the unmodified `main` baseline, exercise `/hotdeal` with a deterministic local API harness, and record request count, transferred logo bytes, and initial data completion timing.

- [ ] **Step 2: Measure after changes**

Run the same measurement against the feature branch and record the same metrics.

- [ ] **Step 3: Run full verification**

Run:

```bash
poetry run pytest
poetry run ruff check .
```

Expected: both pass.

### Task 5: Merge, Deploy, Monitor, Report

**Files:**
- No code files.

- [ ] **Step 1: Commit and merge**

Commit the completed change on `perf/hotdeal-initial-load`, merge to `main`, and push `main`.

- [ ] **Step 2: Monitor deployment**

Use GitHub Actions to confirm the deploy workflow completes. After deployment, verify production `/health`, API logs, worker logs, and `/hotdeal` behavior.

- [ ] **Step 3: Send Korean completion email**

Send a Korean completion report including changed scope, measured before/after results, test/lint results, deployment status, and monitoring outcome.
