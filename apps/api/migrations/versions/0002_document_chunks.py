"""document chunks for runbook RAG (pgvector, 384 dimensions)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        """
        CREATE TABLE document_chunks (
            id SERIAL PRIMARY KEY,
            chunk_id VARCHAR(200) NOT NULL UNIQUE,
            source VARCHAR(200) NOT NULL,
            heading VARCHAR(300) NOT NULL,
            content TEXT NOT NULL,
            embedding vector(384) NOT NULL
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE document_chunks")
