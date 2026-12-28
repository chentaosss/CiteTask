"""add chunk position constraints

Revision ID: e87a3edc13fa
Revises: 481c37fa85d9
Create Date: 2026-12-11 19:20:57.637528

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e87a3edc13fa'
down_revision = '481c37fa85d9'
branch_labels = None
depends_on = None


def upgrade():
    op.create_unique_constraint(
        "uq_chunks_document_position","chunks",["document_id","position"],
    )
    op.create_check_constraint(
        "ck_chunks_position_positive","chunks","position >= 1",
    )


def downgrade():
    op.drop_constraint("ck_chunks_position_positive","chunks",type_="check")
    op.drop_constraint("uq_chunks_document_position","chunks",type_="unique")
