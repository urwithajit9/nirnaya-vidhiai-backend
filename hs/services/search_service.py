from hs.models import ItcHsMaster
from api.services.vector_service import VectorService
from api.services.llm_service import LLMService, LLMUnavailable
from hs.services.predict_repository import HSPredictRepository
from hs.services.prompt_service import SUMMARY_SYSTEM


class HSSearchService:

    def __init__(self):
        self.vector_service = VectorService()
        self.repo = HSPredictRepository()
        self.llm = LLMService()

    def search(self, query, schedule_type):

        records = ItcHsMaster.objects.filter(schedule_type=schedule_type)
        # Half the list at most, so keyword matches cannot crowd out the closest meanings.
        keyword_ids = list(
            records.filter(description__icontains=query)
            .order_by("hs_code")
            .values_list("id", flat=True)[:10]
        )
        similar = self.repo.hybrid_search(
            query=query,
            embedding=self.vector_service.embed(query),
            schedule_type=schedule_type,
            limit=20,
        )

        ids = list(dict.fromkeys(keyword_ids + [row["id"] for row in similar]))[:20]
        by_id = ItcHsMaster.objects.in_bulk(ids)
        results = [by_id[i] for i in ids if i in by_id]

        return results, self.summarize(query, results)

    def summarize(self, query, records):
        if not records:
            return None
        try:
            return self.llm.get_reasoning(
                query=f"Summarize the main classification options for: {query}",
                context="\n".join(f"{r.hs_code} - {r.description}" for r in records[:10]),
                system=SUMMARY_SYSTEM,
            )
        except LLMUnavailable:
            # The codes are still useful without the summary.
            return None
