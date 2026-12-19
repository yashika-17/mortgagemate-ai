"""add document analysis columns

Sprint 5: the documents table gains the results of reading each file (extracted text,
how it was read, the classifier's guess, and whether a human should look).

`server_default` gives rows that ALREADY exist a sensible value ("not analysed yet"),
because a new NOT NULL column needs something to put in old rows.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-19 23:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # batch_alter_table lets SQLite (which cannot alter tables in place) work too.
    with op.batch_alter_table('documents') as batch:
        batch.add_column(sa.Column('extracted_text', sa.Text(), nullable=False, server_default=''))
        batch.add_column(sa.Column('extraction_method', sa.Text(), nullable=False, server_default='none'))
        batch.add_column(sa.Column('page_count', sa.Integer(), nullable=False, server_default='0'))
        batch.add_column(sa.Column('predicted_type', sa.Text(), nullable=False, server_default='unknown'))
        batch.add_column(sa.Column('confidence', sa.Float(), nullable=False, server_default='0'))
        batch.add_column(sa.Column('needs_review', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column('review_reasons', sa.JSON(), nullable=False, server_default='[]'))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('documents') as batch:
        for column in ('review_reasons', 'needs_review', 'confidence', 'predicted_type',
                       'page_count', 'extraction_method', 'extracted_text'):
            batch.drop_column(column)
