"""Config is fail-loud: missing required env raises; provided env loads cleanly."""

import pytest

from ragstore.config import load_settings, require_llm

REQUIRED = {
    "RAGSTORE_API_KEY": "secret",
    "SQLITE_PATH": "/tmp/ragstore.db",
    "EMBEDDING_BASE_URL": "http://embed.local/v1",
    "EMBEDDING_MODEL": "text-embedding-3-small",
    "EMBEDDING_API_KEY": "ek",
    "EMBEDDING_DIM": "1024",
}


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    # Wipe anything that could leak in from the real environment or a .env file.
    for key in (*REQUIRED, "LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)


def _seed(monkeypatch):
    for key, value in REQUIRED.items():
        monkeypatch.setenv(key, value)


def test_missing_required_raises_runtime_error(monkeypatch):
    with pytest.raises(RuntimeError) as exc:
        load_settings(_env_file=None)
    msg = str(exc.value)
    assert "configuration" in msg.lower()
    # The clear message names the missing fields.
    assert "ragstore_api_key" in msg.lower()


def test_loads_when_required_present(monkeypatch):
    _seed(monkeypatch)
    settings = load_settings(_env_file=None)
    assert settings.ragstore_api_key == "secret"
    assert settings.embedding_dim == 1024
    # LLM optional at startup.
    assert settings.llm_base_url is None


def test_weaviate_startup_wait_defaults_and_override(monkeypatch):
    _seed(monkeypatch)
    settings = load_settings(_env_file=None)
    assert settings.weaviate_startup_timeout == 60.0
    assert settings.weaviate_startup_backoff == 2.0
    monkeypatch.setenv("WEAVIATE_STARTUP_TIMEOUT", "5")
    monkeypatch.setenv("WEAVIATE_STARTUP_BACKOFF", "0.5")
    overridden = load_settings(_env_file=None)
    assert overridden.weaviate_startup_timeout == 5.0
    assert overridden.weaviate_startup_backoff == 0.5


def test_require_llm_fails_loud_when_unset(monkeypatch):
    _seed(monkeypatch)
    settings = load_settings(_env_file=None)
    with pytest.raises(RuntimeError, match="LLM_BASE_URL"):
        require_llm(settings)


def test_require_llm_returns_triple_when_set(monkeypatch):
    _seed(monkeypatch)
    monkeypatch.setenv("LLM_BASE_URL", "http://llm.local/v1")
    monkeypatch.setenv("LLM_MODEL", "gpt-x")
    monkeypatch.setenv("LLM_API_KEY", "lk")
    settings = load_settings(_env_file=None)
    assert require_llm(settings) == ("http://llm.local/v1", "gpt-x", "lk")


# --- Secrets via *_FILE indirection (Docker/K8s secret-file pattern) ---------


def test_secret_read_from_file_and_stripped(monkeypatch, tmp_path):
    """A required secret can be supplied via <NAME>_FILE; trailing newline stripped."""
    _seed(monkeypatch)
    monkeypatch.delenv("EMBEDDING_API_KEY", raising=False)
    secret_file = tmp_path / "embedding.key"
    secret_file.write_text("file-embed-key\n")
    monkeypatch.setenv("EMBEDDING_API_KEY_FILE", str(secret_file))
    settings = load_settings(_env_file=None)
    assert settings.embedding_api_key == "file-embed-key"


def test_secret_value_and_file_both_set_raises(monkeypatch, tmp_path):
    """Supplying both the value and the *_FILE is ambiguous → fail loud."""
    _seed(monkeypatch)  # sets EMBEDDING_API_KEY
    secret_file = tmp_path / "embedding.key"
    secret_file.write_text("file-embed-key")
    monkeypatch.setenv("EMBEDDING_API_KEY_FILE", str(secret_file))
    with pytest.raises(RuntimeError, match="both"):
        load_settings(_env_file=None)


def test_required_secret_missing_value_and_file_raises(monkeypatch):
    """A required secret with neither value nor file still fails loud."""
    _seed(monkeypatch)
    monkeypatch.delenv("EMBEDDING_API_KEY", raising=False)
    with pytest.raises(RuntimeError) as exc:
        load_settings(_env_file=None)
    assert "embedding_api_key" in str(exc.value).lower()


def test_secret_file_unreadable_raises(monkeypatch, tmp_path):
    """A *_FILE pointing at a missing path fails loud."""
    _seed(monkeypatch)
    monkeypatch.delenv("EMBEDDING_API_KEY", raising=False)
    monkeypatch.setenv("EMBEDDING_API_KEY_FILE", str(tmp_path / "nope.key"))
    with pytest.raises(RuntimeError, match="EMBEDDING_API_KEY_FILE"):
        load_settings(_env_file=None)


def test_optional_secret_llm_from_file(monkeypatch, tmp_path):
    """Optional secrets (LLM_API_KEY) also support the *_FILE variant."""
    _seed(monkeypatch)
    monkeypatch.setenv("LLM_BASE_URL", "http://llm.local/v1")
    monkeypatch.setenv("LLM_MODEL", "gpt-x")
    secret_file = tmp_path / "llm.key"
    secret_file.write_text("file-llm-key\n")
    monkeypatch.setenv("LLM_API_KEY_FILE", str(secret_file))
    settings = load_settings(_env_file=None)
    assert require_llm(settings) == ("http://llm.local/v1", "gpt-x", "file-llm-key")
