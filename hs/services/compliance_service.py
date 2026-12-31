import re

from api.services.llm_service import LLMService, LLMUnavailable
from hs.services.hs_service import HSService
from hs.services.predict_service import HSPredictService
from hs.services.prompt_service import COMPLIANCE_QUERY, QA_SYSTEM
from hs.services.rag_service import WHOLE_CHAPTER, HSRAGService

# Requirements that the official conditions mention by name.
REQUIREMENTS = (
    ("BIS certification", r"\bBIS\b|Bureau of Indian Standards"),
    ("Quality Control Order", r"Quality Control Order|\bQCO\b"),
    ("FSSAI requirements", r"\bFSSAI\b|Food Safety"),
    ("Drug regulator (CDSCO/DCGI) requirements", r"Drugs? Controller|\bDCGI\b|\bCDSCO\b|Drugs and Cosmetics"),
    ("Plant or animal quarantine", r"quarantine|phytosanitary|sanitary (?:import )?permit"),
    ("Wildlife or CITES rules", r"wild ?life|\bCITES\b"),
    ("Registration or import monitoring", r"monitoring system|registration|\bSIMS\b|\bPIMS\b|\bCHIMS\b"),
    ("Minimum price", r"CIF value|minimum (?:import|export) price|\bMIP\b|\bMEP\b"),
    ("Authorisation, licence or permission", r"authori[sz]ation|licen[cs]e|\bNOC\b|no objection|prior permission"),
)

NOT_CHECKED = (
    "Customs duty, GST and cess rates",
    "Anti-dumping and safeguard duties",
    "Rules of the other country, and sanctions",
    "Changes made after the documents were loaded",
)


def assess(policy, conditions):
    """Return (status, message) from the official policy alone. The AI has no say in it."""
    policy = (policy or "").lower()
    if "prohibited" in policy:
        return "prohibited", "The schedule marks this code as Prohibited. Read the conditions for exceptions."
    if "restricted" in policy:
        message = "The schedule marks this code as Restricted. You normally need a DGFT authorisation."
        if conditions:
            message += " Read the conditions, because they may contain exceptions."
        return "restricted", message
    if "state trading" in policy or policy.startswith("ste"):
        return "restricted", "Trade in this code normally goes through a State Trading Enterprise."
    if policy == "free":
        if conditions:
            return "conditions", "The schedule marks this code as Free, but conditions apply."
        return "free", "The schedule marks this code as Free and lists no conditions."
    return "unknown", "The schedule gives no policy for this code. It may be out of date, so check a similar code."


def find_requirements(conditions):
    return [name for name, pattern in REQUIREMENTS if re.search(pattern, conditions, re.IGNORECASE)]


def official_policy(record, chapter):
    """Describe one code from the schedule alone. `chapter` holds the chapter conditions it refers to, or None."""
    conditions = "\n\n".join(filter(None, [record.policy_conditions, chapter]))
    # Conditions of the chapter that belong to other codes must not become requirements.
    own = record.policy_conditions if chapter and chapter.startswith(WHOLE_CHAPTER) else conditions
    status, message = assess(record.policy, conditions)
    metadata = record.metadata or {}
    return {
        "hs_code": record.hs_code,
        "path": metadata.get("path") or record.description,
        "schedule_type": record.schedule_type,
        "policy": record.policy,
        "policy_conditions": conditions or None,
        "notification": metadata.get("notification"),
        "notification_date": metadata.get("notification_date"),
        "status": status,
        "message": message,
        "requirements": find_requirements(own or ""),
    }


class ComplianceService:

    def report(self, description, schedule_type, hs_code=""):
        alternatives, reason, ai_failed = [], None, False
        hs_code = re.sub(r"[ .]", "", hs_code)
        if not hs_code:
            service = HSPredictService()
            found = service.predict(description, schedule_type)
            ai_failed = service.ai_failed
            if not found["predictions"]:
                return None
            alternatives, reason = found["predictions"][1:], found["explanation"]
            hs_code = found["predictions"][0]["hs_code"]

        record = HSService.get_by_code(hs_code, schedule_type)
        if not record or record.hs_level != 8:
            return None

        rag = HSRAGService()
        policy = official_policy(record, rag.chapter_conditions(record))
        context, sources = rag.build_context_for_hs(record)
        try:
            # A second call could make the user wait for another two minutes.
            summary = None if ai_failed else LLMService().get_reasoning(
                f"Product: {description}\n{COMPLIANCE_QUERY}", context, system=QA_SYSTEM
            )
        except LLMUnavailable:
            # The official policy is still worth showing.
            summary = None

        return {
            **policy,
            "code_reason": reason,
            "alternatives": alternatives,
            "not_checked": NOT_CHECKED,
            "summary": summary,
            "sources": sources,
        }
