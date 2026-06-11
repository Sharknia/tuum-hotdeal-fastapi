from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

from app.src.core.time import ensure_utc
from app.src.domain.hotdeal.enums import SiteName
from app.src.domain.user.schemas import UserResponse


class CrawledKeyword(BaseModel):
    id: str
    title: str
    link: str
    price: str | None = None
    meta_data: str | None = None
    site_name: SiteName
    search_url: str


class KeywordCreateRequest(BaseModel):
    title: str


class KeywordResponse(BaseModel):
    id: int
    title: str
    wdate: datetime

    model_config = ConfigDict(from_attributes=True)

    @field_validator("wdate", mode="after")
    @classmethod
    def normalize_wdate_to_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


class SiteInfo(BaseModel):
    name: SiteName
    display_name: str
    search_url_template: str


class HotdealBootstrapResponse(BaseModel):
    user: UserResponse
    sites: list[SiteInfo]
    keywords: list[KeywordResponse]
