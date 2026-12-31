from api.services.vector_service import VectorService
from api.services.llm_service import LLMService, LLMUnavailable
from hs.services.codes import extract_hs_codes
from hs.services.predict_repository import HSPredictRepository
from hs.services.prompt_service import PREDICT_SYSTEM

# shortcut: uncalibrated cut-off for unrelated input, tune it on a labelled product set
MIN_VECTOR_SCORE = 0.25


class HSPredictService:

    def __init__(self):
        self.vector = VectorService()
        self.repo = HSPredictRepository()
        self.llm = LLMService()
        self.ai_failed = False

    def predict(self, description: str, schedule_type: str):

        candidates = [
            c
            for c in self.repo.hybrid_search(
                query=description,
                embedding=self.vector.embed(description),
                schedule_type=schedule_type,
                limit=10,
            )
            if c["vector_score"] >= MIN_VECTOR_SCORE
        ]

        if not candidates:
            return {"predictions": [], "explanation": None}

        try:
            explanation = self.llm.get_reasoning(
                query=description,
                context="\n".join(
                    f"{c['hs_code']} - {c['path'][-330:]}" for c in candidates
                ),
                system=PREDICT_SYSTEM,
            )
        except LLMUnavailable:
            # The matching codes are still worth showing.
            self.ai_failed, explanation = True, ""

        valid_codes = {c["hs_code"] for c in candidates}
        chosen = next(
            (code for code in extract_hs_codes(explanation) if code in valid_codes), None
        )
        if chosen:
            candidates.sort(key=lambda c: c["hs_code"] != chosen)
        else:
            # There is no explanation, or it is about a code we do not offer.
            explanation = None

        return {
            "predictions": [
                {
                    "hs_code": c["hs_code"],
                    "description": c["description"],
                    "path": c["path"],
                    "chapter": c["chapter"],
                    "policy": c["policy"],
                    "policy_conditions": c["policy_conditions"],
                    "score": round(c["vector_score"], 3),
                }
                for c in candidates[:5]
            ],
            "explanation": explanation,
        }
