"""Add optional customer email address for email notifications."""

from alembic import op
import sqlalchemy as sa

revision = "0002_customer_email"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("email", sa.String(length=254), nullable=True))
    op.create_unique_constraint("uq_customers_email", "customers", ["email"])


def downgrade() -> None:
    op.drop_constraint("uq_customers_email", "customers", type_="unique")
    op.drop_column("customers", "email")
