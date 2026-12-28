from hs.models import ItcHsMaster
from api.services.llm_service import MAX_CONTEXT_CHARS, format_sources
from api.services.vector_service import VectorService


def format_record(record: ItcHsMaster):
    return (
        f"HS Code: {record.hs_code}\n"
        f"Policy: {record.policy or 'Not recorded'}\n"
        f"Policy Conditions: {record.policy_conditions or 'None recorded'}\n"
        f"Chapter: {record.chapter_num}\n"
        f"Description: {(record.metadata or {}).get('path') or record.description}\n"
    )


class HSRAGService:

    def __init__(self):
        self.vector_service = VectorService()

    def build_context_for_hs(self, hs_record: ItcHsMaster):

        vector_docs = self.vector_service.find_context(
            query=(hs_record.metadata or {}).get("path") or hs_record.description or hs_record.hs_code,
            limit=5,
        )

        structured = format_record(hs_record)
        if "chapter" in (hs_record.policy_conditions or "").lower():
            # Conditions such as "Policy Condition 2 of the Chapter" are stored on the chapter's row.
            chapter = ItcHsMaster.objects.filter(
                hs_level=2,
                chapter_num=hs_record.chapter_num,
                schedule_type=hs_record.schedule_type,
            ).first()
            if chapter and chapter.policy_conditions:
                structured += f"Chapter Policy Conditions:\n{chapter.policy_conditions}"
        structured = structured[: MAX_CONTEXT_CHARS // 2]
        header = f"HS DATA ({hs_record.schedule_type}):\n{structured}\n\nDOCUMENTS:\n"
        context = header + format_sources(vector_docs, MAX_CONTEXT_CHARS - len(header))

        return context, vector_docs
