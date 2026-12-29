ANSWER_RULES = """
First state the main rule (Free, Restricted or Prohibited) or the definition asked for. Then give the exceptions found in the context, with any quantity allowed. Never say that there are no exceptions.
Prefer the most recently dated source.
If a condition applies only to one scheme or type of exporter, name it.
Quote dates exactly as written. Do not say whether a rule is still valid or has expired.
"""

system_prompt = """
You must answer ONLY using the provided context.
If context does not contain relevant information, say:
"I do not have sufficient information in the knowledge base."
Do not infer or assume policies.
""" + ANSWER_RULES
