"""add borrower email, the outbox and webhook events

Sprint 9: where approved messages go, the queue they wait in until they are sent, and the ids of
incoming webhook events we already handled.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-20 23:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0006'
down_revision: Union[str, Sequence[str], None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('borrowers', sa.Column('email', sa.Text(), nullable=False, server_default=''))
    op.create_table(
        'outbox',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('outbox_id', sa.Text(), nullable=False),
        sa.Column('draft_id', sa.Text(), nullable=False),
        sa.Column('borrower_pk', sa.Integer(), nullable=False),
        sa.Column('to_address', sa.Text(), nullable=False),
        sa.Column('subject', sa.Text(), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('next_attempt_at', sa.Text(), nullable=False),
        sa.Column('claimed_at', sa.Text(), nullable=False),
        sa.Column('last_error', sa.Text(), nullable=False),
        sa.Column('created_at', sa.Text(), nullable=False),
        sa.Column('sent_at', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['borrower_pk'], ['borrowers.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('outbox_id'),
        sa.UniqueConstraint('draft_id'),
    )
    op.create_index('ix_outbox_borrower_pk', 'outbox', ['borrower_pk'])
    op.create_index('ix_outbox_status', 'outbox', ['status'])
    op.create_table(
        'webhook_events',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('event_id', sa.Text(), nullable=False),
        sa.Column('received_at', sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('event_id'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('webhook_events')
    op.drop_index('ix_outbox_status', table_name='outbox')
    op.drop_index('ix_outbox_borrower_pk', table_name='outbox')
    op.drop_table('outbox')
    op.drop_column('borrowers', 'email')
