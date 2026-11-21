"""Create persistent email OTP storage."""

from alembic import context, op
import sqlalchemy as sa

revision = "20261121_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not context.is_offline_mode() and sa.inspect(bind).has_table("email_otps", schema="public"):
        otp_table_exists = True
    else:
        otp_table_exists = False
    if not otp_table_exists:
        op.create_table(
            "email_otps",
            sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True, nullable=False),
            sa.Column("email", sa.String(length=320), nullable=False),
            sa.Column("purpose", sa.String(length=32), nullable=False),
            sa.Column("otp_hash", sa.String(length=64), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_sent_at", sa.DateTime(), nullable=False),
            sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("email", "purpose", name="uq_email_otps_email_purpose"),
            schema="public",
        )
        op.create_index("ix_email_otps_email", "email_otps", ["email"], schema="public")

    if not context.is_offline_mode() and sa.inspect(bind).has_table(
        "email_change_requests", schema="public"
    ):
        existing_columns = {
            column["name"]
            for column in sa.inspect(bind).get_columns("email_change_requests", schema="public")
        }
        if "attempts" not in existing_columns:
            op.add_column(
                "email_change_requests",
                sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
                schema="public",
            )


def downgrade() -> None:
    bind = op.get_bind()
    if context.is_offline_mode() or sa.inspect(bind).has_table("email_otps", schema="public"):
        op.drop_index("ix_email_otps_email", table_name="email_otps", schema="public")
        op.drop_table("email_otps", schema="public")
