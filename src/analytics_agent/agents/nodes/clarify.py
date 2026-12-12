"""The clarifying-question exit (Week 3, Day 2). The graph ends and the user asks again."""

OFF_TOPIC_REPLY = (
    "I can only answer questions about the e-commerce warehouse (customers, products, "
    "orders, returns and marketing spend). What would you like to know about that data?"
)
DEFAULT_QUESTION = "Could you say which measure and time period you mean?"


def clarification(clean_question: str, question: str | None) -> dict:
    return {
        "clean_question": clean_question,
        "needs_clarification": True,
        "clarifying_question": (question or "").strip() or DEFAULT_QUESTION,
    }


def proceed(clean_question: str) -> dict:
    return {
        "clean_question": clean_question,
        "needs_clarification": False,
        "clarifying_question": None,
    }
