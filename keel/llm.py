"""LLM abstraction: a real Anthropic-backed client, and a deterministic mock for tests.

Keel's hard core (grounded verification) never trusts the LLM's word — the LLM only *proposes*
(code, plans, counterexample tests); execution decides. So the LLM is a swappable component, and
Keel's systems are testable with MockLLM and no API key. Live runs need ANTHROPIC_API_KEY (the
ToS-sanctioned programmatic path, not the Max subscription)."""

from __future__ import annotations

DEFAULT_MODEL = "claude-opus-4-8"


class LLM:
    def complete(self, system: str, prompt: str) -> str:
        raise NotImplementedError


class AnthropicLLM(LLM):
    """Real client. Uses adaptive thinking + streaming per the Anthropic SDK guidance."""

    def __init__(self, model: str = DEFAULT_MODEL, api_key: str = None, max_tokens: int = 8000):
        import anthropic
        self.client = anthropic.Anthropic() if api_key is None else anthropic.Anthropic(api_key=api_key)
        self.model = model
        self.max_tokens = max_tokens

    def complete(self, system: str, prompt: str) -> str:
        with self.client.messages.stream(
            model=self.model,
            max_tokens=self.max_tokens,
            thinking={"type": "adaptive"},
            system=system,
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            msg = stream.get_final_message()
        return "".join(b.text for b in msg.content if b.type == "text")


class MockLLM(LLM):
    """Deterministic stand-in. `responder(system, prompt) -> str`."""

    def __init__(self, responder):
        self.responder = responder
        self.calls = []

    def complete(self, system: str, prompt: str) -> str:
        self.calls.append((system, prompt))
        return self.responder(system, prompt)
