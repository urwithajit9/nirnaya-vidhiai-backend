import re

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


WHOLE_CHAPTER = "All conditions of this chapter (only some may apply):"
CONDITION_REFERENCE = re.compile(
    r"con\w*tions?\s*(?:nos?\b\.?)?\s*((?:\(?\d+\)?\s*(?:,|&|and|to)?\s*)+)", re.IGNORECASE
)
CONDITION_START = re.compile(r"^\s*(\d+)\.\s", re.MULTILINE)


def select_conditions(reference, chapter_text):
    """Return only the numbered chapter conditions that a code refers to, or None when that is unclear."""
    lists = CONDITION_REFERENCE.findall(reference)
    wanted = {int(n) for numbers in lists for n in re.findall(r"\d+", numbers)}
    starts = list(CONDITION_START.finditer(chapter_text))
    found = [int(s.group(1)) for s in starts]
    # A repeated number means a nested list, so the text cannot be split safely.
    if not wanted or len(found) != len(set(found)) or not wanted <= set(found):
        return None
    if any("to" in numbers.lower() for numbers in lists):
        return None
    ends = [s.start() for s in starts[1:]] + [len(chapter_text)]
    return "\n".join(
        chapter_text[s.start():end].strip() for s, n, end in zip(starts, found, ends) if n in wanted
    )


class HSRAGService:

    def __init__(self):
        self.vector_service = VectorService()

    def chapter_conditions(self, hs_record: ItcHsMaster):
        """Conditions such as "Policy Condition 2 of the Chapter" are stored on the chapter's row."""
        if "chapter" not in (hs_record.policy_conditions or "").lower():
            return None
        chapter = ItcHsMaster.objects.filter(
            hs_level=2,
            chapter_num=hs_record.chapter_num,
            schedule_type=hs_record.schedule_type,
        ).first()
        if not chapter or not chapter.policy_conditions:
            return None
        return select_conditions(hs_record.policy_conditions, chapter.policy_conditions) or (
            f"{WHOLE_CHAPTER}\n{chapter.policy_conditions}"
        )

    def build_context_for_hs(self, hs_record: ItcHsMaster):

        vector_docs = self.vector_service.find_context(
            query=(hs_record.metadata or {}).get("path") or hs_record.description or hs_record.hs_code,
        )

        structured = format_record(hs_record)
        chapter = self.chapter_conditions(hs_record)
        if chapter:
            structured += f"Chapter Policy Conditions:\n{chapter}"
        structured = structured[: MAX_CONTEXT_CHARS // 2]
        header = f"HS DATA ({hs_record.schedule_type}):\n{structured}\n\nDOCUMENTS:\n"
        context = header + format_sources(vector_docs, MAX_CONTEXT_CHARS - len(header))

        return context, vector_docs
