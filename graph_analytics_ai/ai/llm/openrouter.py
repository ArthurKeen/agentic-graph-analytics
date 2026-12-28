"""
OpenRouter LLM provider implementation.

OpenRouter provides access to 100+ LLM models through a unified API.
https://openrouter.ai/
"""

import asyncio
import json
import time
import requests
from typing import Dict, List, Any, Optional

try:
    import aiohttp

    AIOHTTP_AVAILABLE = True
except ImportError:
    AIOHTTP_AVAILABLE = False

from .base import (
    LLMProvider,
    LLMConfig,
    LLMResponse,
    LLMProviderError,
    LLMRateLimitError,
    LLMAuthenticationError,
    report_response,
)

# OpenRouter pricing per 1M tokens (approximate, as of Dec 2025)
OPENROUTER_PRICING = {
    "google/gemini-2.0-flash-001:free": {"input": 0, "output": 0},
    "google/gemini-2.5-flash": {"input": 0.10, "output": 0.10},
    "google/gemini-pro": {"input": 0.50, "output": 1.50},
    "anthropic/claude-3.5-sonnet": {"input": 3.00, "output": 15.00},
    "openai/gpt-4o": {"input": 2.50, "output": 10.00},
    "openai/gpt-3.5-turbo": {"input": 0.50, "output": 1.50},
}


class OpenRouterProvider(LLMProvider):
    """
    OpenRouter LLM provider.

    Provides access to multiple LLM providers through OpenRouter's unified API.

    Example:
        >>> from graph_analytics_ai.ai.llm import OpenRouterProvider, LLMConfig
        >>>
        >>> config = LLMConfig(
        ...     api_key="sk-or-v1-...",
        ...     model="google/gemini-2.5-flash",
        ...     max_tokens=4000,
        ...     temperature=0.7
        ... )
        >>> provider = OpenRouterProvider(config)
        >>>
        >>> response = provider.generate("What is graph analytics?")
        >>> print(response.content)
        >>> print(f"Cost: ${response.cost_usd:.4f}")
    """

    BASE_URL = "https://openrouter.ai/api/v1"

    def __init__(self, config: LLMConfig):
        """
        Initialize OpenRouter provider.

        Args:
            config: LLM configuration with OpenRouter API key.
        """
        super().__init__(config)
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {config.api_key}",
                "HTTP-Referer": "https://github.com/ArthurKeen/graph-analytics-ai",
                "X-Title": "Graph Analytics AI",
            }
        )
        self._async_session: Optional[aiohttp.ClientSession] = None

    def __del__(self):
        """
        Cleanup on garbage collection.

        Ensures async session is properly closed even if context manager wasn't used.
        """
        if self._async_session and not self._async_session.closed:
            try:
                # Try to close the session
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    # If loop is running, create a task to close
                    loop.create_task(self.close_async())
                else:
                    # If loop is not running, run it to completion
                    loop.run_until_complete(self.close_async())
            except Exception:
                # Best-effort cleanup, don't raise during garbage collection
                pass

    def generate(self, prompt: str, **kwargs) -> LLMResponse:
        """Generate text from a prompt using OpenRouter."""
        messages = [{"role": "user", "content": prompt}]
        return self.chat(messages, **kwargs)

    def generate_structured(
        self, prompt: str, schema: Dict[str, Any], **kwargs
    ) -> Dict[str, Any]:
        """
        Generate structured output matching a schema.

        Instructs the LLM to return JSON matching the provided schema.
        """
        # Enhance prompt with schema instructions
        schema_str = json.dumps(schema, indent=2)
        enhanced_prompt = f"""{prompt}

Please respond with valid JSON matching this schema:
{schema_str}

Return only the JSON, no additional text."""

        response = self.generate(enhanced_prompt, **kwargs)

        # Parse JSON from response
        try:
            # Try to extract JSON if wrapped in markdown
            content = response.content.strip()
            if content.startswith("```json"):
                content = content.split("```json")[1].split("```")[0].strip()
            elif content.startswith("```"):
                content = content.split("```")[1].split("```")[0].strip()

            result = json.loads(content)
            return result
        except json.JSONDecodeError as e:
            raise LLMProviderError(
                f"Failed to parse JSON from LLM response: {e}\n"
                f"Response: {response.content[:500]}"
            )

    def chat(self, messages: List[Dict[str, str]], **kwargs) -> LLMResponse:
        """Generate response from conversation history."""
        # Merge kwargs with config
        params = {
            "model": self.config.model,
            "messages": messages,
            "max_tokens": kwargs.get("max_tokens", self.config.max_tokens),
            "temperature": kwargs.get("temperature", self.config.temperature),
        }

        # Make request with retry logic
        for attempt in range(self.config.max_retries):
            try:
                response = self._make_request(params)
                return self._parse_response(response)

            except LLMRateLimitError:
                if attempt < self.config.max_retries - 1:
                    # Exponential backoff
                    wait_time = 2**attempt
                    time.sleep(wait_time)
                    continue
                raise

            except LLMAuthenticationError:
                # Don't retry auth errors
                raise

            except LLMProviderError:
                if attempt < self.config.max_retries - 1:
                    time.sleep(1)
                    continue
                raise

        raise LLMProviderError(f"Failed after {self.config.max_retries} attempts")

    async def generate_async(self, prompt: str, **kwargs) -> LLMResponse:
        """Generate text from a prompt using OpenRouter (async version)."""
        messages = [{"role": "user", "content": prompt}]
        return await self.chat_async(messages, **kwargs)

    async def generate_structured_async(
        self, prompt: str, schema: Dict[str, Any], **kwargs
    ) -> Dict[str, Any]:
        """
        Generate structured output matching a schema (async version).

        Instructs the LLM to return JSON matching the provided schema.
        """
        # Enhance prompt with schema instructions
        schema_str = json.dumps(schema, indent=2)
        enhanced_prompt = f"""{prompt}

Please respond with valid JSON matching this schema:
{schema_str}

Return only the JSON, no additional text."""

        response = await self.generate_async(enhanced_prompt, **kwargs)

        # Parse JSON from response
        try:
            # Try to extract JSON if wrapped in markdown
            content = response.content.strip()
            if content.startswith("```json"):
                content = content.split("```json")[1].split("```")[0].strip()
            elif content.startswith("```"):
                content = content.split("```")[1].split("```")[0].strip()

            result = json.loads(content)
            return result
        except json.JSONDecodeError as e:
            raise LLMProviderError(
                f"Failed to parse JSON from LLM response: {e}\n"
                f"Response: {response.content[:500]}"
            )

    async def chat_async(self, messages: List[Dict[str, str]], **kwargs) -> LLMResponse:
        """Generate response from conversation history (async version)."""
        if not AIOHTTP_AVAILABLE:
            # Fall back to sync version in executor
            return await super().chat_async(messages, **kwargs)

        # Merge kwargs with config
        params = {
            "model": self.config.model,
            "messages": messages,
            "max_tokens": kwargs.get("max_tokens", self.config.max_tokens),
            "temperature": kwargs.get("temperature", self.config.temperature),
        }

        # Make request with retry logic
        for attempt in range(self.config.max_retries):
            try:
                response = await self._make_request_async(params)
                return self._parse_response(response)

            except LLMRateLimitError:
                if attempt < self.config.max_retries - 1:
                    # Exponential backoff
                    wait_time = 2**attempt
                    await asyncio.sleep(wait_time)
                    continue
                raise

            except LLMAuthenticationError:
                # Don't retry auth errors
                raise

            except LLMProviderError:
                if attempt < self.config.max_retries - 1:
                    await asyncio.sleep(1)
                    continue
                raise

        raise LLMProviderError(f"Failed after {self.config.max_retries} attempts")

    async def _make_request_async(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Make async HTTP request to OpenRouter API."""
        if not AIOHTTP_AVAILABLE:
            raise LLMProviderError(
                "aiohttp is required for async requests. Install with: pip install aiohttp"
            )

        url = f"{self.BASE_URL}/chat/completions"

        # Get or create async session
        if self._async_session is None or self._async_session.closed:
            self._async_session = aiohttp.ClientSession(
                headers={
                    "Authorization": f"Bearer {self.config.api_key}",
                    "HTTP-Referer": "https://github.com/ArthurKeen/graph-analytics-ai",
                    "X-Title": "Graph Analytics AI",
                    "Content-Type": "application/json",
                }
            )

        try:
            async with self._async_session.post(
                url,
                json=params,
                timeout=aiohttp.ClientTimeout(total=self.config.timeout),
            ) as response:
                response_data = await response.json()

                # Handle different error codes
                if response.status == 401:
                    raise LLMAuthenticationError(
                        "Invalid API key. Please check your OPENROUTER_API_KEY."
                    )

                elif response.status == 429:
                    raise LLMRateLimitError(
                        "Rate limit exceeded. Please try again later."
                    )

                elif response.status >= 400:
                    error_msg = f"API error {response.status}"
                    if "error" in response_data:
                        error_msg += f": {response_data['error']}"
                    else:
                        error_msg += f": {str(response_data)[:200]}"

                    raise LLMProviderError(error_msg)

                return response_data

        except asyncio.TimeoutError:
            raise LLMProviderError(
                f"Request timed out after {self.config.timeout} seconds"
            )

        except aiohttp.ClientError as e:
            raise LLMProviderError(f"Request failed: {e}")

    async def close_async(self):
        """Close async session."""
        if self._async_session and not self._async_session.closed:
            await self._async_session.close()

    def _make_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Make HTTP request to OpenRouter API."""
        url = f"{self.BASE_URL}/chat/completions"

        try:
            response = self.session.post(url, json=params, timeout=self.config.timeout)

            # Handle different error codes
            if response.status_code == 401:
                raise LLMAuthenticationError(
                    "Invalid API key. Please check your OPENROUTER_API_KEY."
                )

            elif response.status_code == 429:
                raise LLMRateLimitError("Rate limit exceeded. Please try again later.")

            elif response.status_code >= 400:
                error_msg = f"API error {response.status_code}"
                try:
                    error_data = response.json()
                    if "error" in error_data:
                        error_msg += f": {error_data['error']}"
                except Exception:
                    error_msg += f": {response.text[:200]}"

                raise LLMProviderError(error_msg)

            return response.json()

        except requests.exceptions.Timeout:
            raise LLMProviderError(
                f"Request timed out after {self.config.timeout} seconds"
            )

        except requests.exceptions.RequestException as e:
            raise LLMProviderError(f"Request failed: {e}")

    def _parse_response(self, response_data: Dict[str, Any]) -> LLMResponse:
        """Parse OpenRouter API response."""
        try:
            choice = response_data["choices"][0]
            content = choice["message"]["content"]

            usage = response_data.get("usage") or {}
            prompt_tokens = usage.get("prompt_tokens", 0)
            completion_tokens = usage.get("completion_tokens", 0)
            total_tokens = usage.get("total_tokens", 0)

            # What OpenRouter billed, else the price table. None when neither
            # knows, so an unpriced call is not reported as free.
            cost = usage.get("cost")
            if not isinstance(cost, (int, float)) or isinstance(cost, bool):
                cost = (
                    self.estimate_cost(prompt_tokens, completion_tokens)
                    if usage and self.config.model in OPENROUTER_PRICING
                    else None
                )

            parsed = LLMResponse(
                content=content,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                model=response_data.get("model", self.config.model),
                metadata={
                    "cost_usd": cost,
                    "finish_reason": choice.get("finish_reason"),
                    "id": response_data.get("id"),
                },
            )
            report_response(parsed)
            return parsed

        except (KeyError, IndexError) as e:
            raise LLMProviderError(
                f"Unexpected response format: {e}\n"
                f"Response: {json.dumps(response_data)[:500]}"
            )

    def estimate_cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        """
        Estimate cost for given token counts using OpenRouter pricing.

        Returns cost in USD.
        """
        model = self.config.model

        # Get pricing for model (default to unknown if not found)
        pricing = OPENROUTER_PRICING.get(model, {"input": 0, "output": 0})

        # Calculate cost (pricing is per 1M tokens)
        input_cost = (prompt_tokens / 1_000_000) * pricing["input"]
        output_cost = (completion_tokens / 1_000_000) * pricing["output"]

        return input_cost + output_cost

    @property
    def name(self) -> str:
        """Provider name."""
        return "openrouter"
