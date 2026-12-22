"""split usage_logs.cache_tok, rename slack_message_log.sent_ad

- usage_logs.cache_tok -> cache_write_tok + cache_read_tok (프롬프트 캐시 쓰기/읽기 분리)
- slack_message_log.sent_ad -> sent_at (오타 수정)

Revision ID: b7e2a91c4d10
Revises: 63c9bf45f8be
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b7e2a91c4d10'
down_revision: Union[str, Sequence[str], None] = '63c9bf45f8be'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('usage_logs', sa.Column('cache_write_tok', sa.Integer(), server_default='0', nullable=False))
    op.add_column('usage_logs', sa.Column('cache_read_tok', sa.Integer(), server_default='0', nullable=False))
    op.drop_column('usage_logs', 'cache_tok')
    op.alter_column('slack_message_log', 'sent_ad', new_column_name='sent_at')


def downgrade() -> None:
    op.alter_column('slack_message_log', 'sent_at', new_column_name='sent_ad')
    op.add_column('usage_logs', sa.Column('cache_tok', sa.Integer(), server_default='0', nullable=False))
    op.drop_column('usage_logs', 'cache_read_tok')
    op.drop_column('usage_logs', 'cache_write_tok')
