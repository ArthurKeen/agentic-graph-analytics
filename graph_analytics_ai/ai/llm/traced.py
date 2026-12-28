"""An LLM provider wrapper that records every call on a trace collector.

Agents hand their provider to analyzers, extractors and report generators, which
call it directly. Recording inside ``Agent.reason()`` therefore missed every call
a real workflow makes. Wrapping the provider records them all, whoever calls it.
"""

import asyncio
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

from .base import LLMProvider, LLMResponse, collect_responses


class TracedLLMProvider(LLMProvider):
    """Delegates to *inner* and records an LLM_CALL_START/END pair per call.

    A call that raises is recorded too, with the tokens of any response that
    arrived: a structured call whose reply is not valid JSON was still billed.
    """

    def __init__(self, inner: Any, trace_collector: Any, agent_name: str):
        # Not calling super().__init__: config belongs to the inner provider
        # and is reached through __getattr__.
        self._inner = inner
        self._collector = trace_collector
        self._agent_name = agent_name

    def __getattr__(self, attr: str) -> Any:
        # Only reached for names this class does not define. Private names are
        # not forwarded, so a half-built instance cannot recurse on _inner.
        if attr.startswith("_"):
            raise AttributeError(attr)
        return getattr(self._inner, attr)

    @property
    def inner(self) -> Any:
        """The wrapped provider."""
        return self._inner

    @property
    def name(self) -> str:
        return self._inner.name

    @property
    def model_name(self) -> str:
        return self._inner.model_name

    def estimate_cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        return self._inner.estimate_cost(prompt_tokens, completion_tokens)

    def generate(self, prompt: str, **kwargs) -> LLMResponse:
        with self._record("generate", len(prompt)) as call:
            call["result"] = self._inner.generate(prompt, **kwargs)
        return call["result"]

    def generate_structured(
        self, prompt: str, schema: Dict[str, Any], **kwargs
    ) -> Dict[str, Any]:
        with self._record("generate_structured", len(prompt)) as call:
            call["result"] = self._inner.generate_structured(prompt, schema, **kwargs)
        return call["result"]

    def chat(self, messages: List[Dict[str, str]], **kwargs) -> LLMResponse:
        with self._record("chat", _messages_length(messages)) as call:
            call["result"] = self._inner.chat(messages, **kwargs)
        return call["result"]

    async def generate_async(self, prompt: str, **kwargs) -> LLMResponse:
        if not hasattr(self._inner, "generate_async"):
            # A provider without async support: its sync call, off the loop.
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(
                None, lambda: self.generate(prompt, **kwargs)
            )
        with self._record("generate_async", len(prompt)) as call:
            call["result"] = await self._inner.generate_async(prompt, **kwargs)
        return call["result"]

    async def generate_structured_async(
        self, prompt: str, schema: Dict[str, Any], **kwargs
    ) -> Dict[str, Any]:
        with self._record("generate_structured_async", len(prompt)) as call:
            call["result"] = await self._inner.generate_structured_async(
                prompt, schema, **kwargs
            )
        return call["result"]

    async def chat_async(self, messages: List[Dict[str, str]], **kwargs) -> LLMResponse:
        with self._record("chat_async", _messages_length(messages)) as call:
            call["result"] = await self._inner.chat_async(messages, **kwargs)
        return call["result"]

    @contextmanager
    def _record(self, method: str, prompt_length: int) -> Iterator[Dict[str, Any]]:
        from ..tracing import TraceEventType

        self._collector.record_event(
            TraceEventType.LLM_CALL_START,
            agent_name=self._agent_name,
            data={"method": method, "prompt_length": prompt_length},
        )
        call: Dict[str, Any] = {}
        error: Optional[str] = None
        started = time.perf_counter()
        with collect_responses() as responses:
            try:
                yield call
            except BaseException as e:
                # The type only: provider errors quote the model's reply.
                error = type(e).__name__
                raise
            finally:
                duration_ms = (time.perf_counter() - started) * 1000
                # A provider that does not report its responses still returns
                # one from generate() and chat().
                result = call.get("result")
                if not responses and isinstance(result, LLMResponse):
                    responses = [result]
                data = {"method": method, **_usage(responses)}
                if not responses and error is None:
                    data["cost_known"] = False
                if error is not None:
                    data["error"] = error
                self._collector.record_event(
                    TraceEventType.LLM_CALL_END,
                    agent_name=self._agent_name,
                    duration_ms=duration_ms,
                    data=data,
                )


def trace_llm_calls(provider: Any, trace_collector: Any, agent_name: str) -> Any:
    """Wrap *provider* so its calls are recorded, or return it bare.

    Re-wrapping replaces the earlier wrapper, so a call is never counted twice.
    """
    if isinstance(provider, TracedLLMProvider):
        provider = provider.inner
    if provider is None or trace_collector is None:
        return provider
    return TracedLLMProvider(provider, trace_collector, agent_name)


def _messages_length(messages: List[Dict[str, str]]) -> int:
    return sum(len(str(m.get("content") or "")) for m in messages)


def _usage(responses: List[LLMResponse]) -> Dict[str, Any]:
    # Several responses when one call was retried or split by the provider.
    costs = [r.known_cost_usd for r in responses]
    return {
        "tokens_input": sum(r.prompt_tokens or 0 for r in responses),
        "tokens_output": sum(r.completion_tokens or 0 for r in responses),
        "response_length": sum(len(r.content or "") for r in responses),
        "cost_usd": sum(c for c in costs if c is not None),
        "cost_known": all(c is not None for c in costs),
    }
