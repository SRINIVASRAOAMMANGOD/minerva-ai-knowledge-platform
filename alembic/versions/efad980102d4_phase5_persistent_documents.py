"""phase5_persistent_documents

Revision ID: efad980102d4
Revises: f66ded1373e1
Create Date: 2026-11-28 14:59:46.768113

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'efad980102d4'
down_revision: Union[str, Sequence[str], None] = 'f66ded1373e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('documents') as batch_op:
        batch_op.add_column(sa.Column('storage_backend', sa.String(length=32), nullable=False, server_default='local'))
        batch_op.add_column(sa.Column('storage_key', sa.String(length=1024), nullable=True))
        batch_op.add_column(sa.Column('file_size', sa.Integer(), nullable=False, server_default='0'))
        batch_op.add_column(sa.Column('content_type', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('error_message', sa.String(length=512), nullable=True))
        batch_op.alter_column(
            'status',
            existing_type=sa.VARCHAR(length=10),
            type_=sa.Enum('pending', 'uploaded', 'processing', 'processed', 'indexed', 'failed', name='doc_status_enum'),
            existing_nullable=False,
        )
        batch_op.create_index(op.f('ix_documents_storage_key'), ['storage_key'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('documents') as batch_op:
        batch_op.drop_index(op.f('ix_documents_storage_key'))
        batch_op.alter_column(
            'status',
            existing_type=sa.Enum('pending', 'uploaded', 'processing', 'processed', 'indexed', 'failed', name='doc_status_enum'),
            type_=sa.VARCHAR(length=10),
            existing_nullable=False,
        )
        batch_op.drop_column('error_message')
        batch_op.drop_column('content_type')
        batch_op.drop_column('file_size')
        batch_op.drop_column('storage_key')
        batch_op.drop_column('storage_backend')
