from django.db.models import Q

from hs.models import ItcHsMaster
from api.services.vector_service import VectorService
from api.services.llm_service import MAX_CONTEXT_CHARS, LLMService, format_sources
from hs.services.codes import extract_hs_codes
from hs.services.compliance_service import official_policy
from hs.services.prompt_service import QA_SYSTEM
from hs.services.rag_service import HSRAGService, format_record

MAX_POLICIES = 5


class HSAskService:

    def __init__(self):
        self.vector = VectorService()
        self.llm = LLMService()

    def get_structured_context(self, codes, schedule_type):
        # Include the parent heading and subheading of each code.
        wanted = {code[:length] for code in codes for length in (4, 6, 8)}
        matches = Q(hs_code__in=wanted)
        for code in codes:
            if len(code) < 8:
                # The policy is stored on the eight-digit codes.
                matches |= Q(hs_code__startswith=code, hs_level=8)
        records = ItcHsMaster.objects.filter(
            matches, schedule_type=schedule_type
        ).order_by("-hs_level", "hs_code")

        return "\n".join(format_record(r) for r in records)[: MAX_CONTEXT_CHARS // 2]

    def get_policies(self, question, schedule_type):
        """The official policy of each eight-digit code in the question. The AI has no say in it."""
        codes = [c for c in extract_hs_codes(question) if len(c) == 8][:MAX_POLICIES]
        if not codes:
            return []
        rag = HSRAGService()
        records = ItcHsMaster.objects.filter(hs_code__in=codes, schedule_type=schedule_type)
        return [
            official_policy(r, rag.chapter_conditions(r))
            for r in sorted(records, key=lambda r: codes.index(r.hs_code))
        ]

    def ask(self, question, schedule_type="import"):

        structured_context = self.get_structured_context(
            extract_hs_codes(question), schedule_type
        )
        vector_docs = self.vector.find_context(query=question)

        if not structured_context and not vector_docs:
            return "No relevant information found in the knowledge base.", [], []

        header = f"HS DATA ({schedule_type}):\n{structured_context}\n\nDOCUMENTS:\n"
        context = header + format_sources(vector_docs, MAX_CONTEXT_CHARS - len(header))

        codes = [c for c in extract_hs_codes(question) if len(c) == 8]
        answer, next_questions = self.llm.answer_with_next_questions(
            question, context, system=QA_SYSTEM, hs_code=codes[0] if len(codes) == 1 else None
        )

        unknown = self.find_unknown_codes(answer)
        if unknown:
            answer = (
                "The answer was withheld because it mentioned HS codes that are not "
                f"in the official schedule: {', '.join(unknown)}."
            )
            next_questions = []

        return answer, vector_docs, next_questions

    def find_unknown_codes(self, answer):
        # Only 8-digit codes: shorter numbers are often years or amounts.
        codes = [c for c in extract_hs_codes(answer) if len(c) == 8]
        if not codes:
            return []
        known = set(
            ItcHsMaster.objects.filter(hs_code__in=codes).values_list("hs_code", flat=True)
        )
        return [c for c in codes if c not in known]
