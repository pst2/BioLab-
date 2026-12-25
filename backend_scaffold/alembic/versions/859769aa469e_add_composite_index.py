from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '859769aa469e'
down_revision: Union[str, None] = '0003_enforce_alembic_only'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index('ix_genes_symbol_organism', 'genes', ['symbol', 'organism'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_genes_symbol_organism', table_name='genes')
