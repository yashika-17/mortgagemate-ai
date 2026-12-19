"""add document readability columns

Sprint 6.5: every document now gets a readability verdict (OK, NEEDS_REVIEW or UNREADABLE) and a
record of what was measured about the picture. Older rows get "OK" and an empty record, because they
were never measured (their `needs_review` flag still tells the truth about them).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-20 16:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: Union[str, Sequence[str], None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('documents') as batch:
        batch.add_column(sa.Column('readability', sa.Text(), nullable=False, server_default='OK'))
        batch.add_column(sa.Column('quality', sa.JSON(), nullable=False, server_default='{}'))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('documents') as batch:
        batch.drop_column('quality')
        batch.drop_column('readability')
