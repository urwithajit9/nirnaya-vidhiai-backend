from django.db import connection
from typing import List

# Merges closeness in meaning with keyword matches by rank (reciprocal rank fusion).
# The partial indexes in vidhi-ai-nirnaya/database/schema.sql match these WHERE clauses.
HYBRID_SQL = """
    WITH by_meaning AS (
        SELECT id, row_number() OVER (ORDER BY distance) AS place
        FROM (
            SELECT id, embedding <=> %(embedding)s::vector AS distance
            FROM itc_hs_master
            WHERE schedule_type = %(schedule)s AND hs_level = 8 AND embedding IS NOT NULL
            ORDER BY embedding <=> %(embedding)s::vector
            LIMIT 30
        ) nearest
    ),
    words AS (
        SELECT replace(plainto_tsquery('english', %(query)s)::text, '&', '|')::tsquery AS terms
    ),
    by_keyword AS (
        SELECT id, row_number() OVER (ORDER BY relevance DESC, hs_code) AS place
        FROM (
            SELECT id, hs_code,
                   ts_rank(to_tsvector('english', metadata->>'path'), words.terms, 1) AS relevance
            FROM itc_hs_master, words
            WHERE schedule_type = %(schedule)s AND hs_level = 8 AND embedding IS NOT NULL
              AND to_tsvector('english', metadata->>'path') @@ words.terms
            ORDER BY relevance DESC, hs_code
            LIMIT 30
        ) matched
    ),
    merged AS (
        SELECT id, sum(1.0 / (20 + place)) AS rank_score
        FROM (SELECT * FROM by_meaning UNION ALL SELECT * FROM by_keyword) hits
        GROUP BY id
    )
    SELECT id, hs_code, description, chapter_num, policy, policy_conditions,
           1 - (embedding <=> %(embedding)s::vector), coalesce(metadata->>'path', description, '')
    FROM merged JOIN itc_hs_master USING (id)
    ORDER BY rank_score DESC, hs_code
    LIMIT %(limit)s
"""


class HSPredictRepository:

    def hybrid_search(
        self, query: str, embedding: List[float], schedule_type: str, limit=10
    ):
        """Return eight-digit codes, best match first."""
        with connection.cursor() as cur:
            cur.execute(HYBRID_SQL, {
                "query": query,
                "embedding": embedding,
                "schedule": schedule_type,
                "limit": limit,
            })
            rows = cur.fetchall()

        return [
            {
                "id": r[0],
                "hs_code": r[1],
                "description": r[2],
                "chapter": r[3],
                "policy": r[4],
                "policy_conditions": r[5],
                "vector_score": float(r[6]),
                "path": r[7],
            }
            for r in rows
        ]
