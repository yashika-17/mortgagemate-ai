"""add document field extraction columns

Sprint 6: each document can now hold the fields an LLM read out of it, plus whether those fields
passed our checks. `fields` may be empty (NULL) for documents that were never extracted, and
`server_default` gives existing rows a sensible value for the NOT NULL columns.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-20 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('documents') as batch:
        batch.add_column(sa.Column('fields_status', sa.Text(), nullable=False, server_default='not_run'))
        batch.add_column(sa.Column('fields', sa.JSON(), nullable=True))
        batch.add_column(sa.Column('fields_reasons', sa.JSON(), nullable=False, server_default='[]'))
        batch.add_column(sa.Column('fields_model', sa.Text(), nullable=False, server_default=''))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('documents') as batch:
        for column in ('fields_model', 'fields_reasons', 'fields', 'fields_status'):
            batch.drop_column(column)
