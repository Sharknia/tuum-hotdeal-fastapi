from pathlib import Path


def test_login_page_contains_split_feedback_ui(mock_client):
    response = mock_client.get("/login")

    assert response.status_code == 200
    assert 'id="login-feedback"' in response.text
    assert "관리자 승인 완료 전까지 로그인할 수 없습니다." in response.text


def test_signup_page_contains_pending_approval_notice(mock_client):
    response = mock_client.get("/signup")

    assert response.status_code == 200
    assert 'id="signup-pending"' in response.text
    assert "승인 대기" in response.text
    assert "로그인 페이지로 이동" in response.text


def test_login_script_maps_backend_login_error_details():
    script = Path("static/login.js").read_text(encoding="utf-8")

    assert "User account is not active" in script
    assert "Invalid password" in script
    assert "User not found" in script
    assert "가입 승인 대기 중입니다." in script


def test_signup_script_shows_pending_approval_state():
    script = Path("static/signup.js").read_text(encoding="utf-8")

    assert "showPendingApprovalState" in script
    assert "가입된 이메일입니다" in script or "이미 가입된 이메일입니다" in script
    assert "승인 대기" in Path("static/signup.html").read_text(encoding="utf-8")


def test_hotdeal_page_uses_bootstrap_initializer():
    page = Path("static/hotdeal.html").read_text(encoding="utf-8")

    assert "getHotdealBootstrap()" in page
    assert "initKeywordManager(bootstrap)" in page
    assert "getUserInfo()" not in page


def test_keyword_manager_accepts_bootstrap_data_without_initial_sites_request():
    script = Path("static/js/keyword_manager.js").read_text(encoding="utf-8")

    assert "async function initKeywordManager(initialData = null)" in script
    assert "siteList = initialData.sites || []" in script
    assert "renderKeywords(initialData.keywords || [])" in script


def test_hotdeal_and_admin_use_local_logo_asset():
    hotdeal = Path("static/hotdeal.html").read_text(encoding="utf-8")
    admin = Path("static/admin.html").read_text(encoding="utf-8")
    admin_user_detail = Path("static/admin_user_detail.html").read_text(
        encoding="utf-8"
    )
    stylesheet = Path("static/style.css").read_text(encoding="utf-8")

    assert "supabase.co/storage" not in hotdeal
    assert "supabase.co/storage" not in admin
    assert (
        "supabase.co/storage/v1/object/public/pb//tuum.png" not in admin_user_detail
    )
    assert "supabase.co/storage/v1/object/public/pb//tuum.png" not in stylesheet
    assert "/assets/tuum-logo.c2279347.lossless.webp" in hotdeal
    assert "/assets/tuum-logo.c2279347.lossless.webp" in admin
    assert "/assets/tuum-logo.c2279347.lossless.webp" in admin_user_detail
    assert "/assets/tuum-logo.c2279347.lossless.webp" in stylesheet


def test_static_headers_enable_long_cache_for_versioned_assets():
    headers = Path("static/_headers").read_text(encoding="utf-8")

    assert "/assets/*" in headers
    assert "Cache-Control: public, max-age=31536000, immutable" in headers
