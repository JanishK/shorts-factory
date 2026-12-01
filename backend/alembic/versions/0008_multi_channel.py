"""multi channel: per-channel settings and video.channel_id

Revision ID: 7d1e3b5a9c20
Revises: 5c2f8a91d3e4
Create Date: 2026-12-01 11:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = '7d1e3b5a9c20'
down_revision: Union[str, None] = '5c2f8a91d3e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('channels', sa.Column('enabled', sa.Boolean(), server_default='true', nullable=False))
    op.add_column('channels', sa.Column('daily_upload_cap', sa.Integer(), nullable=True))
    op.add_column('channels', sa.Column('publish_times', postgresql.JSONB(), nullable=True))
    op.add_column('videos', sa.Column('channel_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_videos_channel', 'videos', 'channels', ['channel_id'], ['id'], ondelete='SET NULL')
    op.create_index('ix_videos_channel_id', 'videos', ['channel_id'])
    # Existing uploads belong to the channel they went to.
    op.execute("""UPDATE videos v SET channel_id = p.channel_id FROM publishing_records p
                  WHERE p.video_id = v.id AND p.channel_id IS NOT NULL""")


def downgrade() -> None:
    op.drop_index('ix_videos_channel_id', table_name='videos')
    op.drop_constraint('fk_videos_channel', 'videos', type_='foreignkey')
    op.drop_column('videos', 'channel_id')
    op.drop_column('channels', 'publish_times')
    op.drop_column('channels', 'daily_upload_cap')
    op.drop_column('channels', 'enabled')
