import logging
import os

import requests
from rest_framework.exceptions import APIException

from .prompt_service import system_prompt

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
