from hs.models import ItcHsMaster
from api.services.llm_service import LLMService, LLMUnavailable
from hs.services.prompt_service import SUMMARY_SYSTEM


class HSChapterService:

    def __init__(self):
        self.llm = LLMService()

    def get_chapter_codes(self, chapter_num, schedule_type):

        return ItcHsMaster.objects.filter(
            chapter_num=chapter_num, schedule_type=schedule_type, hs_level__in=[2, 4]
        ).order_by("hs_code")

    def generate_overview(self, chapter_num, records):
        if not records:
            return None
        try:
            return self.llm.get_reasoning(
                query=(
                    f"Provide a high-level overview of Chapter {chapter_num}. "
                    "Explain major product categories and trade relevance."
                ),
                context="\n".join(
                    f"{r.hs_code} - {(r.description or '')[:120]}" for r in records[:30]
                ),
                system=SUMMARY_SYSTEM,
            )
        except LLMUnavailable:
            # The codes are still useful without the overview.
            return None

    def get_chapter(self, chapter_num, schedule_type):

        records = list(self.get_chapter_codes(chapter_num, schedule_type))

        return records, self.generate_overview(chapter_num, records)
