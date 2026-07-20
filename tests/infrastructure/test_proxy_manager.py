from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from app.src.core.config import settings
from app.src.Infrastructure.crawling.proxy_manager import (
    ProxyFailureType,
    ProxyManager,
)

HTML_WITH_SINGLE_PROXY = b"""
<table class="table table-striped table-bordered">
  <tbody>
    <tr>
      <td>10.0.0.1</td><td>8080</td><td></td><td></td><td>anonymous</td><td></td><td>yes</td>
    </tr>
  </tbody>
</table>
"""


def build_proxy_table(rows: list[tuple[str, int, str, str]]) -> bytes:
    html_rows = []
    for host, port, anonymity, https in rows:
        html_rows.append(
            "<tr>"
            f"<td>{host}</td><td>{port}</td><td></td><td></td>"
            f"<td>{anonymity}</td><td></td><td>{https}</td>"
            "</tr>"
        )
    return (
        "<table class='table table-striped table-bordered'><tbody>"
        + "".join(html_rows)
        + "</tbody></table>"
    ).encode()


class FakeResponse:
    content = HTML_WITH_SINGLE_PROXY

    def raise_for_status(self):
        return None


@pytest.fixture
def proxy_manager():
    manager = ProxyManager()
    manager.reset_proxies(clear_history=True)
    yield manager
    manager.reset_proxies(clear_history=True)


def test_classify_failure_type():
    assert ProxyManager.classify_failure(status_code=403) == ProxyFailureType.BLOCKED
    assert ProxyManager.classify_failure(status_code=503) == ProxyFailureType.SERVER
    assert ProxyManager.classify_failure(
        error=RuntimeError("connection attempts failed")
    ) == ProxyFailureType.NETWORK
    assert ProxyManager.classify_failure(
        error=RuntimeError("SSL verify failed")
    ) == ProxyFailureType.SSL
    assert ProxyManager.classify_failure(error=RuntimeError("unknown")) == ProxyFailureType.UNKNOWN


def test_soft_hard_ban_state_transition(proxy_manager):
    proxy_url = "http://1.1.1.1:8080"
    proxy_manager.register_proxy(proxy_url)

    with (
        patch.object(settings, "PROXY_SOFT_BAN_FAILURE_THRESHOLD", 2),
        patch.object(settings, "PROXY_HARD_BAN_FAILURE_THRESHOLD", 3),
        patch.object(settings, "PROXY_SOFT_BAN_TTL_SECONDS", 60),
    ):
        first = proxy_manager.record_proxy_failure(proxy_url, ProxyFailureType.NETWORK)
        assert first.failure_count == 1
        assert first.soft_ban_until is None
        assert first.is_hard_banned is False

        second = proxy_manager.record_proxy_failure(proxy_url, ProxyFailureType.NETWORK)
        assert second.failure_count == 2
        assert second.soft_ban_until is not None
        assert second.is_hard_banned is False

        third = proxy_manager.record_proxy_failure(proxy_url, ProxyFailureType.BLOCKED)
        assert third.failure_count == 3
        assert third.is_hard_banned is True
        assert third.soft_ban_until is None


def test_active_hard_ban_ignores_late_concurrent_failure(proxy_manager):
    proxy_url = "http://1.1.1.1:8080"
    first_failed_at = datetime.now(UTC)
    late_failed_at = first_failed_at + timedelta(seconds=30)
    proxy_manager.register_proxy(proxy_url)

    with (
        patch.object(settings, "PROXY_SOFT_BAN_FAILURE_THRESHOLD", 1),
        patch.object(settings, "PROXY_HARD_BAN_FAILURE_THRESHOLD", 1),
        patch.object(settings, "PROXY_HARD_BAN_TTL_SECONDS", 60),
    ):
        state = proxy_manager.record_proxy_failure(
            proxy_url,
            ProxyFailureType.BLOCKED,
            failed_at=first_failed_at,
        )
        original_hard_ban_until = state.hard_ban_until

        late_state = proxy_manager.record_proxy_failure(
            proxy_url,
            ProxyFailureType.NETWORK,
            failed_at=late_failed_at,
        )

    assert late_state is state
    assert state.failure_count == 1
    assert state.last_failure_type == ProxyFailureType.BLOCKED
    assert state.last_failed_at == first_failed_at
    assert state.hard_ban_until == original_hard_ban_until


def test_soft_ban_ttl_expire_restores_active(proxy_manager):
    proxy_url = "http://2.2.2.2:8080"
    proxy_manager.register_proxy(proxy_url)

    with (
        patch.object(settings, "PROXY_SOFT_BAN_FAILURE_THRESHOLD", 1),
        patch.object(settings, "PROXY_HARD_BAN_FAILURE_THRESHOLD", 10),
        patch.object(settings, "PROXY_SOFT_BAN_TTL_SECONDS", 60),
    ):
        state = proxy_manager.record_proxy_failure(proxy_url, ProxyFailureType.BLOCKED)
        assert state.soft_ban_until is not None

        state.soft_ban_until = datetime.now(UTC) - timedelta(seconds=1)
        next_proxy = proxy_manager.get_next_proxy()

        assert next_proxy == proxy_url
        assert state.soft_ban_until is None


def test_hard_banned_proxy_reintroduced_after_ttl_across_batches(proxy_manager):
    proxy_url = "http://8.8.4.4:8080"
    source_response = FakeResponse()
    source_response.content = build_proxy_table(
        [("8.8.4.4", 8080, "anonymous", "yes")]
    )
    failed_at = datetime.now(UTC)

    with (
        patch.object(settings, "PROXY_SOFT_BAN_FAILURE_THRESHOLD", 1),
        patch.object(settings, "PROXY_HARD_BAN_FAILURE_THRESHOLD", 1),
        patch.object(
            settings,
            "PROXY_HARD_BAN_TTL_SECONDS",
            60,
            create=True,
        ),
        patch.object(settings, "PROXY_HEALTHCHECK_ENABLED", False),
        patch("app.src.Infrastructure.crawling.proxy_manager.requests.get", return_value=source_response),
    ):
        proxy_manager.fetch_proxies()
        proxy_manager.record_proxy_failure(
            proxy_url,
            ProxyFailureType.BLOCKED,
            failed_at=failed_at,
        )
        state = proxy_manager.get_proxy_state(proxy_url)
        assert state is not None
        assert state.is_hard_banned is True

        with patch.object(
            proxy_manager,
            "_now",
            return_value=failed_at + timedelta(seconds=59),
        ):
            proxy_manager.reset_proxies(clear_history=False)
            proxy_manager.fetch_proxies()
            assert proxy_url not in list(proxy_manager.proxies)

        with patch.object(
            proxy_manager,
            "_now",
            return_value=failed_at + timedelta(seconds=61),
        ):
            proxy_manager.reset_proxies(clear_history=False)
            proxy_manager.fetch_proxies()

    assert proxy_url in list(proxy_manager.proxies)
    assert state.is_hard_banned is False
    assert state.failure_count == 0


def test_extract_proxies_from_html_collects_full_table_without_limit(proxy_manager):
    html = build_proxy_table(
        [
            (f"8.8.8.{index}", 8000 + index, "anonymous" if index % 2 else "transparent", "yes")
            for index in range(1, 41)
        ]
    )

    proxies = proxy_manager._extract_proxies_from_html(html)

    assert len(proxies) == 40
    assert proxies[0] == "http://8.8.8.1:8001"
    assert proxies[-1] == "http://8.8.8.40:8040"


def test_fetch_proxies_logs_candidate_pool_breakdown(proxy_manager):
    html = build_proxy_table(
        [
            ("10.0.0.1", 8080, "anonymous", "yes"),
            ("10.0.0.2", 8081, "transparent", "no"),
        ]
    )

    class FakeTableResponse:
        content = html

        def raise_for_status(self):
            return None

    proxy_manager.register_proxy("http://10.0.0.1:8080")

    with (
        patch.object(settings, "PROXY_HEALTHCHECK_ENABLED", False),
        patch(
            "app.src.Infrastructure.crawling.proxy_manager.requests.get",
            return_value=FakeTableResponse(),
        ),
        patch("app.src.Infrastructure.crawling.proxy_manager.logger.info") as mock_logger_info,
    ):
        proxy_manager.fetch_proxies()

    summary_calls = [
        call
        for call in mock_logger_info.call_args_list
        if call.args and call.args[0].startswith("프록시 수집 결과:")
    ]
    assert summary_calls
    summary_message = summary_calls[-1].args[0]
    assert "skipped_existing=%s" in summary_message
    assert "pool_size_before=%s" in summary_message
    assert "pool_size_after=%s" in summary_message
    assert "active=%s" in summary_message


def test_replenish_loop_triggers_until_min_available(proxy_manager):
    proxy_manager.register_proxy("http://1.1.1.1:8080")

    fetch_call_count = {"count": 0}

    def fake_fetch():
        fetch_call_count["count"] += 1
        if fetch_call_count["count"] == 1:
            proxy_manager.register_proxy("http://1.1.1.2:8080")
        if fetch_call_count["count"] == 2:
            proxy_manager.register_proxy("http://1.1.1.3:8080")
        return list(proxy_manager.proxies)

    with (
        patch.object(settings, "PROXY_REPLENISH_ATTEMPTS", 3),
        patch.object(proxy_manager, "fetch_proxies", side_effect=fake_fetch),
    ):
        assert proxy_manager.ensure_min_available_proxies(3) is True

    assert fetch_call_count["count"] == 2
    assert proxy_manager.get_available_proxy_count() == 3


def test_healthcheck_rejects_non_public_proxy_endpoint(proxy_manager):
    with (
        patch.object(settings, "PROXY_HEALTHCHECK_ENABLED", True),
        patch("app.src.Infrastructure.crawling.proxy_manager.requests.get") as mock_get,
    ):
        assert proxy_manager._is_proxy_healthy("http://127.0.0.1:8080") is False
    mock_get.assert_not_called()


def test_healthcheck_accepts_public_proxy_endpoint(proxy_manager):
    fake_response = FakeResponse()
    fake_response.status_code = 200
    with (
        patch.object(settings, "PROXY_HEALTHCHECK_ENABLED", True),
        patch("app.src.Infrastructure.crawling.proxy_manager.requests.get", return_value=fake_response) as mock_get,
    ):
        assert proxy_manager._is_proxy_healthy("http://1.1.1.1:8080") is True
    mock_get.assert_called_once()


def test_healthcheck_rejects_blocked_response(proxy_manager):
    fake_response = FakeResponse()
    fake_response.status_code = 403
    with (
        patch.object(settings, "PROXY_HEALTHCHECK_ENABLED", True),
        patch(
            "app.src.Infrastructure.crawling.proxy_manager.requests.get",
            return_value=fake_response,
        ),
    ):
        assert proxy_manager._is_proxy_healthy("http://1.1.1.1:8080") is False


def test_healthcheck_failure_uses_candidate_without_accumulating_failure(proxy_manager):
    proxy_url = "http://8.8.8.8:8080"
    source_response = FakeResponse()
    source_response.content = build_proxy_table(
        [("8.8.8.8", 8080, "anonymous", "yes")]
    )

    with (
        patch.object(settings, "MIN_AVAILABLE_PROXIES", 1),
        patch(
            "app.src.Infrastructure.crawling.proxy_manager.requests.get",
            return_value=source_response,
        ),
        patch.object(proxy_manager, "_is_proxy_healthy", return_value=False),
    ):
        proxy_manager.fetch_proxies()

    state = proxy_manager.get_proxy_state(proxy_url)
    assert state is not None
    assert state.failure_count == 0
    assert state.last_failure_type is None
    assert state.is_hard_banned is False
    assert proxy_url in proxy_manager.proxies


def test_fetch_proxies_limits_healthchecks_and_reuses_cached_available_count(
    proxy_manager,
):
    source_response = FakeResponse()
    source_response.content = build_proxy_table(
        [
            (f"8.8.8.{index}", 8000 + index, "anonymous", "yes")
            for index in range(1, 13)
        ]
    )
    original_get_available_proxy_count = proxy_manager.get_available_proxy_count

    with (
        patch.object(settings, "MIN_AVAILABLE_PROXIES", 5),
        patch.object(settings, "PROXY_HEALTHCHECK_MAX_CANDIDATES", 2),
        patch(
            "app.src.Infrastructure.crawling.proxy_manager.requests.get",
            return_value=source_response,
        ),
        patch.object(
            proxy_manager,
            "_is_proxy_healthy",
            return_value=False,
        ) as mock_healthcheck,
        patch.object(
            proxy_manager,
            "get_available_proxy_count",
            wraps=original_get_available_proxy_count,
        ) as mock_available_count,
    ):
        proxy_manager.fetch_proxies()

    assert mock_healthcheck.call_count == 5
    assert mock_available_count.call_count == 1
    assert proxy_manager.get_available_proxy_count() == 5


def test_get_metrics_does_not_mutate_soft_ban_state(proxy_manager):
    proxy_url = "http://1.1.1.1:8080"
    proxy_manager.register_proxy(proxy_url)
    state = proxy_manager.get_proxy_state(proxy_url)
    assert state is not None
    state.soft_ban_until = datetime.now(UTC) - timedelta(seconds=1)

    metrics = proxy_manager.get_metrics()

    assert metrics["active_proxy_count"] == 1
    assert state.soft_ban_until is not None

    next_proxy = proxy_manager.get_next_proxy()
    assert next_proxy == proxy_url
    assert state.soft_ban_until is None


def test_rehabilitate_proxy_history_restores_only_targeted_failures(proxy_manager):
    blocked_proxy = "http://1.1.1.1:8080"
    unknown_proxy = "http://1.1.1.2:8080"
    network_proxy = "http://1.1.1.3:8080"
    for proxy_url in (blocked_proxy, unknown_proxy, network_proxy):
        proxy_manager.register_proxy(proxy_url)

    with (
        patch.object(settings, "PROXY_SOFT_BAN_FAILURE_THRESHOLD", 1),
        patch.object(settings, "PROXY_HARD_BAN_FAILURE_THRESHOLD", 2),
        patch.object(settings, "PROXY_SOFT_BAN_TTL_SECONDS", 60),
    ):
        blocked_state = proxy_manager.record_proxy_failure(
            blocked_proxy, ProxyFailureType.BLOCKED
        )
        unknown_state = proxy_manager.record_proxy_failure(
            unknown_proxy, ProxyFailureType.UNKNOWN
        )
        proxy_manager.record_proxy_failure(network_proxy, ProxyFailureType.NETWORK)
        proxy_manager.record_proxy_failure(network_proxy, ProxyFailureType.NETWORK)

    summary = proxy_manager.rehabilitate_proxy_history(
        failure_types={ProxyFailureType.BLOCKED, ProxyFailureType.UNKNOWN},
        reason="algumon_search_endpoint_migration",
    )

    assert summary == {
        "reset": 2,
        "released_soft_bans": 2,
        "released_hard_bans": 0,
        "requeued": 0,
    }
    assert blocked_state.failure_count == 0
    assert blocked_state.soft_ban_until is None
    assert blocked_state.is_hard_banned is False
    assert unknown_state.failure_count == 0
    assert unknown_state.soft_ban_until is None
    assert unknown_state.is_hard_banned is False

    preserved_state = proxy_manager.get_proxy_state(network_proxy)
    assert preserved_state is not None
    assert preserved_state.failure_count == 2
    assert preserved_state.is_hard_banned is True
