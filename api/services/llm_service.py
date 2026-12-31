import logging
import os
import re

import requests
from rest_framework.exceptions import APIException

from hs.services.codes import extract_hs_codes
from .prompt_service import NEXT_QUESTIONS_RULES, system_prompt

logger = logging.getLogger(__name__)

# Must not exceed MAX_PROMPT_LENGTH / MAX_CONTEXT_LENGTH in the deployed LLM service.
MAX_PROMPT_CHARS = int(os.getenv("LLM_MAX_PROMPT_CHARS", "2000"))
MAX_CONTEXT_CHARS = int(os.getenv("LLM_MAX_CONTEXT_CHARS", "12000"))

CONNECT_TIMEOUT = 10
READ_TIMEOUT = 120  # stay under the 150 seconds Modal allows a web request


class LLMUnavailable(APIException):
    status_code = 503
    default_detail = "The AI service is starting up or unavailable. Please try again in a minute."
    default_code = "llm_unavailable"


def format_sources(sources, budget=MAX_CONTEXT_CHARS):
    """Give each source an equal share of the budget, so the model sees part of every source we show."""
    if not sources:
        return ""
    share = budget // len(sources)
    blocks = []
    for number, source in enumerate(sources, 1):
        meta = source.get("metadata") or {}
        title = " | dated ".join(filter(None, [meta.get("title"), meta.get("date")]))
        label = f"[{number}] {title}\n" if title else f"[{number}] "
        blocks.append((label + source["content"])[: share - 2])
    return "\n\n".join(blocks)


MAX_NEXT_QUESTIONS = 3
NEXT_QUESTIONS_RE = re.compile(r"^\W*next questions\b\W*", re.IGNORECASE | re.MULTILINE)


def split_next_questions(text):
    """Split the AI's text into the answer and the questions it suggests."""
    answer, *rest = NEXT_QUESTIONS_RE.split(text, maxsplit=1)
    questions = []
    for line in "".join(rest).splitlines():
        # Drop list marks, bold marks and source numbers. A line cut off by the length limit has no "?".
        line = re.sub(r"^\W*(?:\d[.)]\s+\W*)?|\s*\[[\d, ]+\]|[\s*_\"]+$", "", line)
        if line.endswith("?") and len(line) <= 200 and line not in questions:
            questions.append(line)
    return answer.strip(), questions


def name_hs_code(question, hs_code):
    """Name the code in a question that relies on the answer before it, because each question is answered on its own."""
    # It may ask about a related code, so never add a second one. Four digits can be a year.
    if any(len(code) >= 6 for code in extract_hs_codes(question)):
        return question
    named, count = re.subn(r"\bthis (?:HS )?code\b", f"HS code {hs_code}", question, flags=re.IGNORECASE)
    return named if count else f"{question[:-1]} for HS code {hs_code}?"


class LLMService:
    def __init__(self):
        self.endpoint = os.getenv("MODAL_LLM_URL")
        self.api_key = os.getenv("API_KEY")

    def get_reasoning(self, query: str, context: str, system: str = system_prompt):
        payload = {
            "prompt": f"{system.strip()}\n\nQuestion:\n{query.strip()}"[:MAX_PROMPT_CHARS],
            "context": context.strip()[:MAX_CONTEXT_CHARS],
            "temperature": 0.1,
            "top_p": 0.9,
            "max_tokens": 1024,
        }

        try:
            response = requests.post(
                self.endpoint,
                json=payload,
                headers={"X-API-Key": self.api_key},
                timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
            )
            response.raise_for_status()
            answer = response.json().get("answer")
        except requests.RequestException as exc:
            logger.exception("LLM request failed")
            raise LLMUnavailable() from exc

        if not answer:
            logger.error("LLM returned an empty answer")
            raise LLMUnavailable()
        return answer

    def answer_with_next_questions(self, query, context, system=system_prompt, hs_code=None):
        """Return (answer, questions the user could ask next). Both come from one call to the AI.

        `hs_code` is the code that the whole answer is about, if there is one.
        """
        text = self.get_reasoning(query, context, system + NEXT_QUESTIONS_RULES)
        answer, questions = split_next_questions(text)
        if not answer:
            return text, []
        # Never suggest an HS code that the AI made up.
        known = set(extract_hs_codes(f"{query}\n{context}"))
        questions = [
            q for q in questions
            if q.lower() != query.strip().lower() and known.issuperset(c for c in extract_hs_codes(q) if len(c) == 8)
        ]
        if hs_code:
            questions = [name_hs_code(q, hs_code) for q in questions]
        return answer, questions[:MAX_NEXT_QUESTIONS]
