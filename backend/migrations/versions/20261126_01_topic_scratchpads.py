"""Add user- and topic-scoped scratchpads."""

from alembic import op
import sqlalchemy as sa

revision = "20261126_01"
down_revision = "20261121_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "topic_scratchpads",
        sa.Column("user_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("topic_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["user_id"], ["public.users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["topic_id"], ["public.topics.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "topic_id"),
        schema="public",
    )


def downgrade() -> None:
    op.drop_table("topic_scratchpads", schema="public")
