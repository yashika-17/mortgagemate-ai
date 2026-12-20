"""add borrowers.owner_id

Sprint 12: every borrower file belongs to the user who created it, so people who sign up themselves
only ever see their own files. Existing rows get "" = shared sample data (staff only).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-21 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0008'
down_revision: Union[str, Sequence[str], None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('borrowers', sa.Column('owner_id', sa.Text(), server_default='', nullable=False))
    op.create_index(op.f('ix_borrowers_owner_id'), 'borrowers', ['owner_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_borrowers_owner_id'), table_name='borrowers')
    op.drop_column('borrowers', 'owner_id')
