from datetime import datetime, timedelta

import pytest
from fastapi import Response

from app.src.core.exceptions.client_exceptions import ClientErrors
from app.src.domain.hotdeal.schemas import KeywordResponse


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "request_data, expected_status, mock_side_effect, expected_response",
    [
        # 정상 요청
        (
            {
                "id": 1,
                "title": "Keyword",
            },
            201,
            None,
            {
                "id": 1,
                "title": "keyword",
            },
        ),
        # 키워드 갯수 초과
        (
            {
                "id": 1,
                "title": "Keyword",
            },
            ClientErrors.KEYWORD_COUNT_OVERFLOW.status_code,
            ClientErrors.KEYWORD_COUNT_OVERFLOW,
            {
                "description": ClientErrors.KEYWORD_COUNT_OVERFLOW.description,
                "detail": ClientErrors.KEYWORD_COUNT_OVERFLOW.detail,
            },
        ),
    ],
)
async def test_post_keyword(
    mocker,
    mock_client,
    mock_authenticated_user,
    override_registered_user,
    request_data,
    expected_status,
    mock_side_effect,
    expected_response,
):
    """키워드 등록 API 테스트"""
    # 테스트용 인증 유저 오버라이드
    override_registered_user(mock_authenticated_user)

    if mock_side_effect:
        mocker.patch(
            "app.src.domain.hotdeal.v1.router.register_keyword",
            side_effect=mock_side_effect,
        )
    else:
        mocker.patch(
            "app.src.domain.hotdeal.v1.router.register_keyword",
            return_value=KeywordResponse(id=1, title="keyword", wdate=datetime.now()),
        )

    # API 호출
    response: Response = mock_client.post("/api/hotdeal/v1/keywords", json=request_data)

    # 응답 검증
    assert response.status_code == expected_status

    if expected_response:
        response_data = response.json()
        if isinstance(response_data, dict) and "wdate" in response_data:
            del response_data["wdate"]
        assert response_data == expected_response
    else:
        response_data = response.json()
        assert response_data["title"] == "keyword"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "keyword_id, expected_status, mock_side_effect, expected_response",
    [
        # 정상 요청
        (
            1,
            204,
            None,
            None,
        ),
        # 키워드 존재하지 않음
        (
            1,
            ClientErrors.KEYWORD_NOT_FOUND.status_code,
            ClientErrors.KEYWORD_NOT_FOUND,
            None,
        ),
    ],
)
async def test_delete_my_keyword(
    mocker,
    mock_client,
    mock_authenticated_user,
    override_registered_user,
    keyword_id,
    expected_status,
    mock_side_effect,
    expected_response,
):
    """내 키워드 삭제 API 테스트"""
    # 테스트용 인증 유저 오버라이드
    override_registered_user(mock_authenticated_user)

    if mock_side_effect:
        mocker.patch(
            "app.src.domain.hotdeal.v1.router.unlink_keyword",
            side_effect=mock_side_effect,
        )
    else:
        mocker.patch(
            "app.src.domain.hotdeal.v1.router.unlink_keyword",
            return_value=None,
        )

    # API 호출
    response: Response = mock_client.delete(f"/api/hotdeal/v1/keywords/{keyword_id}")

    # 응답 검증
    assert response.status_code == expected_status

    if expected_response:
        assert response.json() == expected_response


@pytest.mark.asyncio
async def test_get_my_keywords_list(
    mocker,
    mock_client,
    mock_authenticated_user,
    override_registered_user,
):
    """내 키워드 리스트 조회 API 테스트"""
    # 테스트용 인증 유저 오버라이드
    override_registered_user(mock_authenticated_user)

    mocker.patch(
        "app.src.domain.hotdeal.v1.router.view_users_keywords",
        return_value=[KeywordResponse(id=1, title="keyword", wdate=datetime.now())],
    )
    # API 호출
    response: Response = mock_client.get("/api/hotdeal/v1/keywords")

    # 응답 검증
    assert response.status_code == 200
    response_data = response.json()
    parsed_wdate = datetime.fromisoformat(response_data[0]["wdate"].replace("Z", "+00:00"))
    assert parsed_wdate.tzinfo is not None
    assert parsed_wdate.utcoffset() == timedelta(0)
    for item in response_data:
        if "wdate" in item:
            del item["wdate"]
    assert response_data == [
        {"id": 1, "title": "keyword"},
    ]


@pytest.mark.asyncio
async def test_get_hotdeal_bootstrap_returns_user_sites_and_keywords(
    mocker,
    mock_client,
    mock_authenticated_user,
    override_registered_user,
):
    """핫딜 초기 화면에 필요한 사용자, 사이트, 키워드 데이터를 한 번에 조회한다."""
    override_registered_user(mock_authenticated_user)
    mocker.patch(
        "app.src.domain.hotdeal.v1.router.get_user_info",
        return_value={
            "id": "00000000-0000-0000-0000-00000000000a",
            "email": "test@example.com",
            "nickname": "test_user",
            "is_active": True,
            "auth_level": 1,
            "created_at": "2024-12-31T12:00:00Z",
        },
        create=True,
    )
    mocker.patch(
        "app.src.domain.hotdeal.v1.router.view_users_keywords",
        return_value=[KeywordResponse(id=1, title="keyword", wdate=datetime.now())],
    )

    response: Response = mock_client.get("/api/hotdeal/v1/bootstrap")

    assert response.status_code == 200
    payload = response.json()
    assert payload["user"]["nickname"] == "test_user"
    assert payload["keywords"][0]["title"] == "keyword"
    assert payload["sites"]
    assert {"name", "display_name", "search_url_template"} <= set(payload["sites"][0])


class TestGetSitesEndpoint:
    def test_get_sites_returns_200(self, mock_client):
        # when
        response: Response = mock_client.get("/api/hotdeal/v1/sites")

        # then
        assert response.status_code == 200

    def test_get_sites_returns_list(self, mock_client):
        # when
        response: Response = mock_client.get("/api/hotdeal/v1/sites")

        # then
        assert isinstance(response.json(), list)
        assert len(response.json()) > 0

    def test_get_sites_contains_required_fields(self, mock_client):
        # when
        response: Response = mock_client.get("/api/hotdeal/v1/sites")

        # then
        for site in response.json():
            assert "name" in site
            assert "display_name" in site
            assert "search_url_template" in site

    def test_get_sites_contains_all_active_sites(self, mock_client):
        # given
        from app.src.Infrastructure.crawling.crawlers import get_active_sites

        # when
        response: Response = mock_client.get("/api/hotdeal/v1/sites")
        site_names = [site["name"] for site in response.json()]

        # then
        for site in get_active_sites():
            assert site.value in site_names

    def test_get_sites_no_auth_required(self, mock_client):
        # when
        response: Response = mock_client.get("/api/hotdeal/v1/sites")

        # then
        assert response.status_code == 200
