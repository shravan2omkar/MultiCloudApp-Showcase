"""public self-service auth, persisted telemetry and product analytics

Revision ID: 0003_public_product_platform
Revises: 0002_agent_intelligence
Create Date: 2026-12-27 12:00:00.000000
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_public_product_platform"
down_revision: Union[str, None] = "0002_agent_intelligence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ---------------------------------------------------------------- users columns
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("password_hash", sa.String(length=255), nullable=True))
        batch.add_column(
            sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.add_column(sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True))

    # ---------------------------------------------------------------- auth action tokens
    op.create_table(
        "auth_action_tokens",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_auth_action_tokens_user_id", "auth_action_tokens", ["user_id"], unique=False)
    op.create_index(
        "ix_auth_action_tokens_token_hash", "auth_action_tokens", ["token_hash"], unique=True
    )
    op.create_index(
        "ix_auth_action_tokens_user_purpose", "auth_action_tokens", ["user_id", "purpose"], unique=False
    )

    # ---------------------------------------------------------------- request metrics
    op.create_table(
        "request_metric_buckets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("bucket_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("route", sa.String(length=160), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.Column("s2xx", sa.Integer(), nullable=False),
        sa.Column("s3xx", sa.Integer(), nullable=False),
        sa.Column("s4xx", sa.Integer(), nullable=False),
        sa.Column("s5xx", sa.Integer(), nullable=False),
        sa.Column("duration_sum_ms", sa.Float(), nullable=False),
        sa.Column("duration_max_ms", sa.Float(), nullable=False),
        sa.Column("lat_le_100", sa.Integer(), nullable=False),
        sa.Column("lat_le_250", sa.Integer(), nullable=False),
        sa.Column("lat_le_500", sa.Integer(), nullable=False),
        sa.Column("lat_le_1000", sa.Integer(), nullable=False),
        sa.Column("lat_le_2500", sa.Integer(), nullable=False),
        sa.Column("lat_gt_2500", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bucket_start", "route", "method", name="uq_metric_bucket_route_method"),
    )
    op.create_index("ix_metric_bucket_start", "request_metric_buckets", ["bucket_start"], unique=False)

    # ---------------------------------------------------------------- system samples
    op.create_table(
        "system_metric_buckets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("bucket_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("process_cpu_percent", sa.Float(), nullable=True),
        sa.Column("process_rss_mb", sa.Float(), nullable=True),
        sa.Column("load_avg_1m", sa.Float(), nullable=True),
        sa.Column("database_latency_ms", sa.Float(), nullable=True),
        sa.Column("active_sessions", sa.Integer(), nullable=True),
        sa.Column("uptime_seconds", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bucket_start"),
    )

    # ---------------------------------------------------------------- product analytics
    op.create_table(
        "product_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("event", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("path", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_product_events_event", "product_events", ["event"], unique=False)
    op.create_index("ix_product_events_created_at", "product_events", ["created_at"], unique=False)
    op.create_index(
        "ix_product_events_event_created", "product_events", ["event", "created_at"], unique=False
    )

    # ---------------------------------------------------------------- exception events
    op.create_table(
        "exception_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("error_type", sa.String(length=120), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=True),
        sa.Column("route", sa.String(length=160), nullable=True),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_exception_events_created", "exception_events", ["created_at"], unique=False)

    # ---------------------------------------------------------------- incidents
    op.create_table(
        "incidents",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=48), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("summary", sa.String(length=1000), nullable=False),
        sa.Column("route", sa.String(length=160), nullable=True),
        sa.Column("detected_by", sa.String(length=120), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recovery_verified", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_incidents_kind", "incidents", ["kind"], unique=False)
    op.create_index("ix_incidents_status_opened", "incidents", ["status", "opened_at"], unique=False)

    # ---------------------------------------------------------------- deployments
    op.create_table(
        "deployment_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("release", sa.String(length=80), nullable=False),
        sa.Column("environment", sa.String(length=32), nullable=False),
        sa.Column("app_version", sa.String(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.String(length=300), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_deployment_events_started", "deployment_events", ["started_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_deployment_events_started", table_name="deployment_events")
    op.drop_table("deployment_events")
    op.drop_index("ix_incidents_status_opened", table_name="incidents")
    op.drop_index("ix_incidents_kind", table_name="incidents")
    op.drop_table("incidents")
    op.drop_index("ix_exception_events_created", table_name="exception_events")
    op.drop_table("exception_events")
    op.drop_index("ix_product_events_event_created", table_name="product_events")
    op.drop_index("ix_product_events_created_at", table_name="product_events")
    op.drop_index("ix_product_events_event", table_name="product_events")
    op.drop_table("product_events")
    op.drop_table("system_metric_buckets")
    op.drop_index("ix_metric_bucket_start", table_name="request_metric_buckets")
    op.drop_table("request_metric_buckets")
    op.drop_index("ix_auth_action_tokens_user_purpose", table_name="auth_action_tokens")
    op.drop_index("ix_auth_action_tokens_token_hash", table_name="auth_action_tokens")
    op.drop_index("ix_auth_action_tokens_user_id", table_name="auth_action_tokens")
    op.drop_table("auth_action_tokens")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("password_changed_at")
        batch.drop_column("email_verified_at")
        batch.drop_column("email_verified")
        batch.drop_column("password_hash")
