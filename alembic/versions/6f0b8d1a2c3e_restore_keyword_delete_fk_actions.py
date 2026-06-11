"""Restore keyword delete foreign key actions

Revision ID: 6f0b8d1a2c3e
Revises: 5ac426a27c8d
Create Date: 2026-06-11 13:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6f0b8d1a2c3e"
down_revision: str | None = "5ac426a27c8d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "hotdeal_keyword_sites_keyword_id_fkey",
        "hotdeal_keyword_sites",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "hotdeal_keyword_sites_keyword_id_fkey",
        "hotdeal_keyword_sites",
        "hotdeal_keywords",
        ["keyword_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint(
        "user_keywords_keyword_id_fkey", "user_keywords", type_="foreignkey"
    )
    op.create_foreign_key(
        "user_keywords_keyword_id_fkey",
        "user_keywords",
        "hotdeal_keywords",
        ["keyword_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint("user_keywords_user_id_fkey", "user_keywords", type_="foreignkey")
    op.create_foreign_key(
        "user_keywords_user_id_fkey",
        "user_keywords",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_constraint("mail_logs_keyword_id_fkey", "mail_logs", type_="foreignkey")
    op.alter_column(
        "mail_logs",
        "keyword_id",
        existing_type=sa.Integer(),
        nullable=True,
    )
    op.create_foreign_key(
        "mail_logs_keyword_id_fkey",
        "mail_logs",
        "hotdeal_keywords",
        ["keyword_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("mail_logs_keyword_id_fkey", "mail_logs", type_="foreignkey")
    op.execute("DELETE FROM mail_logs WHERE keyword_id IS NULL")
    op.alter_column(
        "mail_logs",
        "keyword_id",
        existing_type=sa.Integer(),
        nullable=False,
    )
    op.create_foreign_key(
        "mail_logs_keyword_id_fkey",
        "mail_logs",
        "hotdeal_keywords",
        ["keyword_id"],
        ["id"],
    )

    op.drop_constraint("user_keywords_user_id_fkey", "user_keywords", type_="foreignkey")
    op.create_foreign_key(
        "user_keywords_user_id_fkey",
        "user_keywords",
        "users",
        ["user_id"],
        ["id"],
    )

    op.drop_constraint(
        "user_keywords_keyword_id_fkey", "user_keywords", type_="foreignkey"
    )
    op.create_foreign_key(
        "user_keywords_keyword_id_fkey",
        "user_keywords",
        "hotdeal_keywords",
        ["keyword_id"],
        ["id"],
    )

    op.drop_constraint(
        "hotdeal_keyword_sites_keyword_id_fkey",
        "hotdeal_keyword_sites",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "hotdeal_keyword_sites_keyword_id_fkey",
        "hotdeal_keyword_sites",
        "hotdeal_keywords",
        ["keyword_id"],
        ["id"],
    )
