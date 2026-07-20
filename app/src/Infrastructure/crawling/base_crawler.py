import asyncio
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import isfinite
from typing import ClassVar

import httpx

from app.src.core.config import settings
from app.src.core.logger import logger
from app.src.domain.hotdeal.enums import SiteName
from app.src.domain.hotdeal.schemas import CrawledKeyword
from app.src.Infrastructure.crawling.browser_fetcher import (
    DEFAULT_USER_AGENT,
    BrowserFetcher,
)
from app.src.Infrastructure.crawling.proxy_manager import ProxyFailureType, ProxyManager

CRAWL_REQUEST_HEADERS = {"User-Agent": DEFAULT_USER_AGENT}


class BaseCrawler(ABC):
    requires_browser: bool = False
    direct_access_enabled: bool = True
    blocked_status_codes: set[int] = {403, 429, 430}
    _direct_access_states: ClassVar[dict[SiteName, bool]] = {}
    _direct_access_probe_locks: ClassVar[dict[SiteName, asyncio.Lock]] = {}

    def __init__(
        self,
        keyword: str,
        client: httpx.AsyncClient,
    ):
        self.keyword = keyword
        self.proxy_manager: ProxyManager = ProxyManager()
        self.results = []
        self.client = client

    @property
    @abstractmethod
    def url(self) -> str:
        pass

    @property
    @abstractmethod
    def site_name(self) -> SiteName:
        pass

    @property
    def search_url(self) -> str:
        return self.url

    @abstractmethod
    def parse(self, html: str) -> list[CrawledKeyword]:
        pass

    @classmethod
    def start_direct_access_batch(cls) -> None:
        """새 배치에서 사이트별 직접 접근 상태를 다시 판정할 수 있도록 초기화합니다."""
        BaseCrawler._direct_access_states.clear()
        BaseCrawler._direct_access_probe_locks.clear()

    def _get_direct_access_state(self) -> bool | None:
        return BaseCrawler._direct_access_states.get(self.site_name)

    def _mark_direct_access_allowed(self) -> None:
        # 같은 시점에 차단 응답을 받은 요청이 있으면 늦은 성공 응답으로 밴을 되돌리지 않습니다.
        if self._get_direct_access_state() is not False:
            BaseCrawler._direct_access_states[self.site_name] = True

    def _ban_direct_access_for_batch(self, reason: str) -> None:
        if self._get_direct_access_state() is False:
            return
        BaseCrawler._direct_access_states[self.site_name] = False
        logger.warning(
            "[METRIC] direct_access_batch_ban site=%s reason=%s",
            self.site_name.value,
            reason,
        )

    def _get_direct_access_probe_lock(self) -> asyncio.Lock:
        lock = BaseCrawler._direct_access_probe_locks.get(self.site_name)
        if lock is None:
            lock = asyncio.Lock()
            BaseCrawler._direct_access_probe_locks[self.site_name] = lock
        return lock

    async def fetch(self, url: str | None = None, timeout: int = 10) -> str | None:
        target_url = url or self.url

        if self.requires_browser:
            return await self._fetch_with_browser(target_url)

        if not self.direct_access_enabled:
            return await self._fetch_with_proxy(target_url, timeout)

        direct_access_state = self._get_direct_access_state()
        if direct_access_state is False:
            return await self._fetch_with_proxy(target_url, timeout)
        if direct_access_state is True:
            return await self._fetch_with_httpx(target_url, timeout)

        # 동시 크롤링에서도 사이트별 첫 직접 probe는 한 요청만 수행합니다.
        async with self._get_direct_access_probe_lock():
            direct_access_state = self._get_direct_access_state()
            if direct_access_state is False:
                return await self._fetch_with_proxy(target_url, timeout)
            if direct_access_state is True:
                return await self._fetch_with_httpx(target_url, timeout)
            return await self._fetch_with_httpx(target_url, timeout)

    async def _fetch_with_httpx(self, url: str, timeout: int = 10) -> str | None:
        logger.debug(f"[{self.keyword}] 요청: {url}")
        try:
            response = await self.client.get(
                url,
                timeout=timeout,
                headers=CRAWL_REQUEST_HEADERS,
            )

            if response.status_code in self.blocked_status_codes:
                self._ban_direct_access_for_batch(f"http_{response.status_code}")
                backoff_seconds = self._get_backoff_seconds(response)
                if self._is_backoff_budget_exceeded(
                    0.0,
                    backoff_seconds,
                ):
                    return None

                if response.status_code == 430:
                    logger.error(f"{response.status_code}: {response.text}")
                logger.warning(
                    "%s: 접근이 차단되었습니다. %.1f초 대기 후 프록시로 재시도합니다.",
                    response.status_code,
                    backoff_seconds,
                )
                await asyncio.sleep(backoff_seconds)
                return await self._fetch_with_proxy(
                    url,
                    timeout,
                    accumulated_backoff_seconds=backoff_seconds,
                )

            response.raise_for_status()
            self._mark_direct_access_allowed()
            logger.debug(f"[{self.keyword}] 요청 성공: {url}")
            return response.text

        except httpx.RequestError as e:
            self._ban_direct_access_for_batch(type(e).__name__)
            logger.error(f"[{self.keyword}] 요청 실패: {e}")
            return await self._fetch_with_proxy(url, timeout)

    async def _fetch_with_browser(self, url: str, wait_seconds: int = 3) -> str | None:
        logger.debug(f"[{self.keyword}] 브라우저 요청: {url}")
        async with BrowserFetcher() as fetcher:
            return await fetcher.fetch(url, wait_seconds=wait_seconds)

    async def _fetch_with_proxy(
        self,
        url: str,
        timeout: int = 20,
        accumulated_backoff_seconds: float = 0.0,
    ) -> str | None:
        for _ in range(15):
            proxy_url = self.proxy_manager.get_next_proxy()
            if not proxy_url:
                logger.error("사용할 수 있는 프록시가 없습니다.")
                return None

            try:
                async with httpx.AsyncClient(
                    proxy=proxy_url,
                    headers=CRAWL_REQUEST_HEADERS,
                ) as proxy_client:
                    response = await proxy_client.get(url, timeout=timeout)

                    if response.status_code == 200:
                        self.proxy_manager.record_proxy_success(proxy_url)
                        logger.debug(f"프록시 {proxy_url}로 요청 성공")
                        return response.text

                    failure_type = ProxyManager.classify_failure(
                        status_code=response.status_code
                    )
                    should_retry, accumulated_backoff_seconds = (
                        await self._handle_proxy_failure(
                            proxy_url=proxy_url,
                            failure_type=failure_type,
                            accumulated_backoff_seconds=accumulated_backoff_seconds,
                            response=response,
                        )
                    )
                    if should_retry:
                        continue
                    return None

            except httpx.RequestError as e:
                failure_type = ProxyManager.classify_failure(error=e)
                should_retry, accumulated_backoff_seconds = (
                    await self._handle_proxy_failure(
                        proxy_url=proxy_url,
                        failure_type=failure_type,
                        accumulated_backoff_seconds=accumulated_backoff_seconds,
                        error=e,
                    )
                )
                if should_retry:
                    continue
                return None

        logger.error(f"[{self.keyword}] 모든 프록시를 사용했지만 요청에 실패했습니다.")
        return None

    async def _handle_proxy_failure(
        self,
        *,
        proxy_url: str,
        failure_type: ProxyFailureType,
        accumulated_backoff_seconds: float,
        response: httpx.Response | None = None,
        error: Exception | None = None,
    ) -> tuple[bool, float]:
        self.proxy_manager.record_proxy_failure(proxy_url, failure_type)
        backoff_seconds = self._get_proxy_backoff_seconds(
            failure_type,
            response=response,
        )
        if response is not None:
            logger.warning(
                "프록시 %s에서 status=%s (failure_type=%s). %.1f초 대기 후 재시도합니다.",
                proxy_url,
                response.status_code,
                failure_type.value,
                backoff_seconds,
            )
        else:
            logger.warning(
                "프록시 %s로 요청 실패: %s (failure_type=%s). %.1f초 대기 후 재시도합니다.",
                proxy_url,
                error,
                failure_type.value,
                backoff_seconds,
            )
        if self._is_backoff_budget_exceeded(
            accumulated_backoff_seconds,
            backoff_seconds,
        ):
            return False, accumulated_backoff_seconds
        await asyncio.sleep(backoff_seconds)
        return True, accumulated_backoff_seconds + backoff_seconds

    def _get_proxy_backoff_seconds(
        self,
        failure_type: ProxyFailureType,
        response: httpx.Response | None = None,
    ) -> float:
        policy_backoff = self.proxy_manager.get_failure_backoff_seconds(failure_type)
        if response is not None and failure_type == ProxyFailureType.BLOCKED:
            retry_after_backoff = self._get_backoff_seconds(response)
            return max(policy_backoff, retry_after_backoff)
        return policy_backoff

    def _get_backoff_seconds(self, response: httpx.Response) -> float:
        base_backoff = max(0.5, settings.CRAWL_BLOCK_BACKOFF_SECONDS)
        max_backoff = max(base_backoff, settings.CRAWL_BLOCK_BACKOFF_MAX_SECONDS)
        retry_after = response.headers.get("Retry-After")
        if not retry_after:
            return base_backoff

        retry_after_seconds = self._parse_retry_after_seconds(retry_after)
        if retry_after_seconds is None:
            return base_backoff

        return min(max_backoff, max(base_backoff, retry_after_seconds))

    def _get_backoff_budget_seconds(self) -> float:
        base_backoff = max(0.5, settings.CRAWL_BLOCK_BACKOFF_SECONDS)
        return max(base_backoff, settings.CRAWL_BLOCK_BACKOFF_BUDGET_SECONDS)

    def _get_site_budget_seconds(self) -> float:
        return max(1.0, settings.CRAWL_SITE_BUDGET_SECONDS)

    def _is_backoff_budget_exceeded(
        self,
        accumulated_backoff_seconds: float,
        next_backoff_seconds: float,
    ) -> bool:
        backoff_budget_seconds = self._get_backoff_budget_seconds()
        projected_backoff_seconds = accumulated_backoff_seconds + next_backoff_seconds
        if projected_backoff_seconds <= backoff_budget_seconds:
            return False

        logger.warning(
            "누적 백오프 예산 %.1f초 초과(현재 %.1f초 + 다음 %.1f초). "
            "프록시 재시도를 종료합니다.",
            backoff_budget_seconds,
            accumulated_backoff_seconds,
            next_backoff_seconds,
        )
        return True

    def _parse_retry_after_seconds(self, retry_after: str) -> float | None:
        try:
            retry_after_seconds = float(retry_after)
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(retry_after)
            except (TypeError, ValueError, OverflowError):
                return None

            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=UTC)

            retry_after_seconds = (retry_at - datetime.now(UTC)).total_seconds()

        if not isfinite(retry_after_seconds):
            return None

        return max(0.0, retry_after_seconds)

    async def fetchparse(self) -> list[CrawledKeyword]:
        site_budget_seconds = self._get_site_budget_seconds()
        try:
            html = await asyncio.wait_for(self.fetch(), timeout=site_budget_seconds)
        except TimeoutError:
            logger.warning(
                "[%s] 사이트 크롤링 시간 제한 %.1f초를 초과하여 중단합니다: %s",
                self.keyword,
                site_budget_seconds,
                self.url,
            )
            html = None

        if html:
            self.results = self.parse(html)
        else:
            logger.error(f"[{self.keyword}] 크롤링 실패: {self.url}")
        return self.results
