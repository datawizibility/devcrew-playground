"""unique constraint on approval_rules (policy_id, step_number)

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-04
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_approval_rules_policy_step",
        "approval_rules",
        ["policy_id", "step_number"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_approval_rules_policy_step",
        "approval_rules",
        type_="unique",
    )
