import json

from django.db import connection
from sentence_transformers import SentenceTransformer
from typing import List, Dict
from datetime import date

DOCUMENT_SQL = """
    WITH by_meaning AS (
        SELECT id, row_number() OVER (ORDER BY distance) AS place
        FROM (
            SELECT id, embedding <=> %(embedding)s::vector AS distance
            FROM knowledge_base
            WHERE effective_date IS NULL OR effective_date <= %(today)s
            ORDER BY embedding <=> %(embedding)s::vector
            LIMIT 30
        ) nearest
    ),
    by_keyword AS (
        SELECT id, row_number() OVER (ORDER BY relevance DESC, id) AS place
        FROM (
            SELECT id, ts_rank_cd(to_tsvector('english', content), terms, 1) AS relevance
            FROM knowledge_base, websearch_to_tsquery('english', %(query)s) AS terms
            WHERE to_tsvector('english', content) @@ terms
              AND (effective_date IS NULL OR effective_date <= %(today)s)
            ORDER BY relevance DESC, id
            LIMIT 30
        ) matched
    ),
    merged AS (
        SELECT id, sum(1.0 / (20 + place)) AS rank_score
        FROM (SELECT * FROM by_meaning UNION ALL SELECT * FROM by_keyword) hits
        GROUP BY id
    )
    SELECT id, content, doc_level, metadata, embedding <=> %(embedding)s::vector
    FROM merged JOIN knowledge_base USING (id)
    WHERE embedding <=> %(embedding)s::vector < %(max_distance)s
    ORDER BY rank_score DESC, id
    LIMIT %(limit)s
"""

USER_DOCUMENT_SQL = """
    SELECT p.id, p.content, 'private',
           jsonb_build_object('title', d.filename, 'page', p.page),
           p.embedding <=> %(embedding)s::vector AS distance
    FROM user_passage p JOIN user_document d ON d.id = p.document_id
    WHERE d.user_id = %(user_id)s AND p.embedding <=> %(embedding)s::vector < %(max_distance)s
    ORDER BY distance
    LIMIT %(limit)s
"""


class VectorService:
    _model = None

    @classmethod
    def get_model(cls):
        if cls._model is None:
            cls._model = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
        return cls._model

    def embed(self, text: str) -> List[float]:
        model = self.get_model()
        return model.encode(text).tolist()


    def find_context(self, query: str, limit: int = 8) -> List[Dict]:
        """Return the best passages, merging closeness in meaning with keyword matches by rank."""
        with connection.cursor() as cur:
            cur.execute(DOCUMENT_SQL, {
                "query": query,
                "embedding": self.embed(query),
                "today": date.today(),
                "max_distance": 0.75,
                "limit": limit,
            })
            rows = cur.fetchall()

        return self._to_sources(rows)

    def find_user_context(self, user_id: str, query: str, limit: int = 4) -> List[Dict]:
        """Return the best passages from this user's own documents only."""
        with connection.cursor() as cur:
            cur.execute(USER_DOCUMENT_SQL, {
                "user_id": user_id,
                "embedding": self.embed(query),
                "max_distance": 0.75,
                "limit": limit,
            })
            return self._to_sources(cur.fetchall())

    @staticmethod
    def _to_sources(rows):
        return [
            {
                "id": r[0],
                "content": r[1],
                "doc_level": r[2],
                # Django returns jsonb from raw SQL as text.
                "metadata": json.loads(r[3]) if r[3] else {},
                "distance": r[4],
            }
            for r in rows
        ]
