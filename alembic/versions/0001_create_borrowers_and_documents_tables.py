"""create borrowers and documents tables

First migration: creates the two tables described in app/orm.py.
upgrade() builds them; downgrade() removes them again (to undo).

Revision ID: 0001
Revises: 
Create Date: 2026-12-19 22:25:29.298717

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('borrowers',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('borrower_id', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('stated_monthly_income', sa.Float(), nullable=False),
    sa.Column('documented_monthly_income', sa.Float(), nullable=False),
    sa.Column('monthly_debt_payments', sa.Float(), nullable=False),
    sa.Column('uploaded_documents', sa.JSON(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('borrower_id')
    )
    op.create_table('documents',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('document_id', sa.Text(), nullable=False),
    sa.Column('borrower_pk', sa.Integer(), nullable=False),
    sa.Column('doc_type', sa.Text(), nullable=False),
    sa.Column('filename', sa.Text(), nullable=False),
    sa.Column('content_type', sa.Text(), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('content', sa.LargeBinary(), nullable=False),
    sa.ForeignKeyConstraint(['borrower_pk'], ['borrowers.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('document_id')
    )
    op.create_index(op.f('ix_documents_borrower_pk'), 'documents', ['borrower_pk'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_documents_borrower_pk'), table_name='documents')
    op.drop_table('documents')
    op.drop_table('borrowers')
