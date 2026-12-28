"""Selecting an LLM provider."""

import pytest

from graph_analytics_ai.ai.llm import (
    LLMProviderError,
    OpenRouterProvider,
    create_llm_provider,
    get_default_provider,
)


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch):
    for name in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "OPENROUTER_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")


def test_openrouter_is_the_default():
    provider = create_llm_provider()
    assert isinstance(provider, OpenRouterProvider)
    assert provider.config.api_key == "test-key"
    assert provider.config.model == "google/gemini-2.5-flash"


def test_provider_name_ignores_case():
    assert isinstance(create_llm_provider("OpenRouter"), OpenRouterProvider)


@pytest.mark.parametrize("name", ["openai", "anthropic", "nonsense"])
@pytest.mark.parametrize("api_key", [None, "key"])
def test_other_providers_are_refused_with_advice_that_works(name, api_key):
    """With or without a key: asking for a missing key first would mislead."""
    with pytest.raises(LLMProviderError) as error:
        create_llm_provider(name, api_key=api_key, model="m")
    message = str(error.value)
    assert f"Unsupported provider: {name}" in message
    assert "OPENROUTER_MODEL=openai/gpt-4o" in message
    assert "pip install" not in message


def test_llm_provider_variable_is_checked(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    with pytest.raises(LLMProviderError, match="Unsupported provider: anthropic"):
        get_default_provider()
