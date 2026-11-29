"""phase10_add_doc_status_enum_values

Revision ID: 923ebde84212
Revises: 1339dd4aaad1
Create Date: 2026-11-29 14:56:47.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '923ebde84212'
down_revision: Union[str, Sequence[str], None] = '1339dd4aaad1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add Phase 5 document lifecycle states to PostgreSQL doc_status_enum."""
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE doc_status_enum ADD VALUE IF NOT EXISTS 'uploaded'")
            op.execute("ALTER TYPE doc_status_enum ADD VALUE IF NOT EXISTS 'processing'")
            op.execute("ALTER TYPE doc_status_enum ADD VALUE IF NOT EXISTS 'processed'")


def downgrade() -> None:
    """PostgreSQL does not support removing enum values safely without type recreation."""
    pass
