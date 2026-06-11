from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.src.core.database import Base
from app.src.core.time import utc_now
from app.src.domain.hotdeal.enums import SiteName


class Keyword(Base):
    __tablename__ = "hotdeal_keywords"
    __table_args__ = (UniqueConstraint("title", name="uq_keywords_title"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String, nullable=False)
    wdate = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    users = relationship(
        "User",
        secondary="user_keywords",
        back_populates="keywords",
        passive_deletes=True,
    )
    mail_logs = relationship(
        "MailLog", back_populates="keyword", passive_deletes=True
    )
    sites = relationship(
        "KeywordSite",
        back_populates="keyword",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class KeywordSite(Base):
    __tablename__ = "hotdeal_keyword_sites"

    keyword_id = Column(
        Integer,
        ForeignKey("hotdeal_keywords.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
    )
    site_name = Column(Enum(SiteName), primary_key=True, nullable=False)
    external_id = Column(String, nullable=False)
    link = Column(String, nullable=True)
    price = Column(String, nullable=True)
    meta_data = Column(Text, nullable=True)
    wdate = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    keyword = relationship("Keyword", back_populates="sites")
