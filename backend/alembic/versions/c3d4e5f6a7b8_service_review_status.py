"""add service review status

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
"""

from alembic import op
import sqlalchemy as sa

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "services",
        sa.Column("review_status", sa.Text(), nullable=False, server_default="approved"),
    )
    op.add_column("services", sa.Column("review_note", sa.Text(), nullable=True))
    op.create_check_constraint(
        "services_review_status_check", "services",
        "review_status IN ('pending', 'approved', 'rejected')",
    )


def downgrade() -> None:
    op.drop_constraint("services_review_status_check", "services", type_="check")
    op.drop_column("services", "review_note")
    op.drop_column("services", "review_status")
