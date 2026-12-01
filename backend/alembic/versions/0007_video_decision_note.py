"""video decision note

Revision ID: 5c2f8a91d3e4
Revises: 41b540fe377c
Create Date: 2026-12-01 03:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '5c2f8a91d3e4'
down_revision: Union[str, None] = '41b540fe377c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('videos', sa.Column('decision_note', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('videos', 'decision_note')
