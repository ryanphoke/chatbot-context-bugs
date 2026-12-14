"""A local stand-in for the OpenAI and Anthropic APIs that records what it was sent.

Any chatbot, in any language, can be pointed at it by changing its SDK's base URL
(OPENAI_BASE_URL, ANTHROPIC_BASE_URL, or the provider's baseURL option). Tests then
check exactly what the app sent the model. See fake_llm/README.md.
"""

from .server import Call, FakeLLMServer, create_app

__all__ = ["Call", "FakeLLMServer", "create_app"]
