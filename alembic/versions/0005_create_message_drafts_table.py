"""create the message_drafts table

Sprint 8: messages the agent writes for borrowers, waiting for (or after) a person's decision.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-20 20:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0005'
down_revision: Union[str, Sequence[str], None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'message_drafts',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('draft_id', sa.Text(), nullable=False),
        sa.Column('borrower_pk', sa.Integer(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('subject', sa.Text(), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('original_body', sa.Text(), nullable=False),
        sa.Column('written_by', sa.Text(), nullable=False),
        sa.Column('gaps', sa.JSON(), nullable=False),
        sa.Column('staff_notes', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.Text(), nullable=False),
        sa.Column('decided_by', sa.Text(), nullable=False),
        sa.Column('decided_at', sa.Text(), nullable=False),
        sa.Column('decision_reason', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['borrower_pk'], ['borrowers.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('draft_id'),
    )
    op.create_index('ix_message_drafts_borrower_pk', 'message_drafts', ['borrower_pk'])
    op.create_index('ix_message_drafts_status', 'message_drafts', ['status'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_message_drafts_status', table_name='message_drafts')
    op.drop_index('ix_message_drafts_borrower_pk', table_name='message_drafts')
    op.drop_table('message_drafts')
