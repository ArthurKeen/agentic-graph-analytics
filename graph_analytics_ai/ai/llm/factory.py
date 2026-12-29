"""
LLM provider factory for creating provider instances.

This module provides a factory function to create the appropriate
LLM provider based on configuration.
"""

import os
from typing import Optional, Tuple

from .base import LLMProvider, LLMConfig, LLMProviderError
from .openrouter import OpenRouterProvider


def create_llm_provider(
    provider: str = "openrouter",
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    **kwargs,
) -> LLMProvider:
    """
    Create an LLM provider instance.

    Args:
        provider: Provider name. Only 'openrouter' is implemented; it serves
            OpenAI, Anthropic, Google and other models.
        api_key: API key for the provider. If None, reads from environment.
        model: Model name to use. If None, reads from environment or uses default.
        **kwargs: Additional configuration parameters.

    Returns:
        Configured LLM provider instance.

    Raises:
        LLMProviderError: If provider is not supported or configuration is invalid.

    Example:
        >>> # Using environment variables
        >>> provider = create_llm_provider()
        >>>
        >>> # Or specify explicitly
        >>> provider = create_llm_provider(
        ...     provider="openrouter",
        ...     api_key="sk-or-v1-...",
        ...     model="google/gemini-2.5-flash"
        ... )
        >>>
        >>> response = provider.generate("Hello!")
    """
    provider = provider.strip().lower()
    if provider != "openrouter":
        raise LLMProviderError(
            f"Unsupported provider: {provider}. The only provider is 'openrouter', "
            "which also serves OpenAI and Anthropic models: set the model instead, "
            "e.g. OPENROUTER_MODEL=openai/gpt-4o. For any other API, pass your own "
            "LLMProvider subclass wherever an llm_provider is accepted."
        )

    # Get configuration from environment if not provided
    if api_key is None:
        api_key = _get_api_key_from_env(provider)

    if model is None:
        model = _get_model_from_env(provider)

    if not api_key:
        raise LLMProviderError(
            f"No API key provided for {provider}. "
            f"Set {provider.upper()}_API_KEY environment variable or pass api_key parameter."
        )

    if not model:
        raise LLMProviderError(
            f"No model specified for {provider}. "
            f"Set {provider.upper()}_MODEL environment variable or pass model parameter."
        )

    # Create configuration
    config = LLMConfig(
        api_key=api_key,
        model=model,
        max_tokens=kwargs.get("max_tokens", int(os.getenv("LLM_MAX_TOKENS", "4000"))),
        temperature=kwargs.get(
            "temperature", float(os.getenv("LLM_TEMPERATURE", "0.7"))
        ),
        timeout=kwargs.get("timeout", int(os.getenv("LLM_TIMEOUT", "60"))),
        max_retries=kwargs.get("max_retries", int(os.getenv("LLM_MAX_RETRIES", "3"))),
        base_url=kwargs.get("base_url"),
    )

    return OpenRouterProvider(config)


def llm_credentials_from_env(
    provider: str = "openrouter",
) -> Optional[Tuple[str, str]]:
    """The ``(api_key, model)`` the environment configures, or None.

    For handing the configured LLM to a library that makes its own calls.
    """
    api_key = _get_api_key_from_env(provider)
    model = _get_model_from_env(provider)
    return (api_key, model) if api_key and model else None


def _get_api_key_from_env(provider: str) -> Optional[str]:
    """Get API key from environment variables."""
    provider = provider.upper()

    # Try provider-specific key first
    key = os.getenv(f"{provider}_API_KEY")
    if key:
        return key

    # Fall back to generic LLM_API_KEY
    return os.getenv("LLM_API_KEY")


def _get_model_from_env(provider: str) -> Optional[str]:
    """Get model name from environment variables."""
    provider = provider.upper()

    # Try provider-specific model first
    model = os.getenv(f"{provider}_MODEL")
    if model:
        return model

    # Fall back to generic LLM_MODEL
    model = os.getenv("LLM_MODEL")
    if model:
        return model

    # Return default models by provider
    defaults = {
        "OPENROUTER": "google/gemini-2.5-flash",
    }

    return defaults.get(provider)


def get_default_provider() -> LLMProvider:
    """
    Get default LLM provider based on environment configuration.

    Reads LLM_PROVIDER environment variable (defaults to 'openrouter')
    and creates provider with environment-based configuration.

    Returns:
        Configured LLM provider instance.

    Raises:
        LLMProviderError: If configuration is invalid.

    Example:
        >>> provider = get_default_provider()
        >>> response = provider.generate("Hello!")
    """
    provider_name = os.getenv("LLM_PROVIDER", "openrouter")
    return create_llm_provider(provider=provider_name)
