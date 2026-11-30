"""Persist YouTube metadata, topic provenance, and per-user topic selections."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261130_01"
down_revision = "20261126_01"
branch_labels = None
depends_on = None


json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("videos", sa.Column("description", sa.Text(), nullable=True), schema="public")
    op.add_column("videos", sa.Column("channel_name", sa.String(length=240), nullable=True), schema="public")
    op.add_column("videos", sa.Column("thumbnail_url", sa.Text(), nullable=True), schema="public")
    op.add_column(
        "videos",
        sa.Column("chapters", json_type, nullable=False, server_default=sa.text("'[]'")),
        schema="public",
    )
    op.add_column(
        "videos",
        sa.Column("captions_info", json_type, nullable=False, server_default=sa.text("'{}'")),
        schema="public",
    )
    op.add_column("videos", sa.Column("analysis_source", sa.String(length=40), nullable=True), schema="public")

    op.add_column("topics", sa.Column("extraction_source", sa.String(length=40), nullable=True), schema="public")
    op.add_column("topics", sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=True), schema="public")
    op.add_column(
        "topics",
        sa.Column("key_concepts", json_type, nullable=False, server_default=sa.text("'[]'")),
        schema="public",
    )
    op.add_column(
        "topics",
        sa.Column("details", json_type, nullable=False, server_default=sa.text("'{}'")),
        schema="public",
    )

    op.create_table(
        "topic_selections",
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("video_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("topic_ids", json_type, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["user_id"], ["public.users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_id"], ["public.videos.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "video_id", name="uq_topic_selection_user_video"),
        schema="public",
    )
    op.create_index("ix_topic_selections_user_id", "topic_selections", ["user_id"], schema="public")
    op.create_index("ix_topic_selections_video_id", "topic_selections", ["video_id"], schema="public")


def downgrade() -> None:
    op.drop_index("ix_topic_selections_video_id", table_name="topic_selections", schema="public")
    op.drop_index("ix_topic_selections_user_id", table_name="topic_selections", schema="public")
    op.drop_table("topic_selections", schema="public")
    op.drop_column("topics", "details", schema="public")
    op.drop_column("topics", "key_concepts", schema="public")
    op.drop_column("topics", "confidence", schema="public")
    op.drop_column("topics", "extraction_source", schema="public")
    op.drop_column("videos", "analysis_source", schema="public")
    op.drop_column("videos", "captions_info", schema="public")
    op.drop_column("videos", "chapters", schema="public")
    op.drop_column("videos", "thumbnail_url", schema="public")
    op.drop_column("videos", "channel_name", schema="public")
    op.drop_column("videos", "description", schema="public")
