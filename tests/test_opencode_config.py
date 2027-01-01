import json
from pathlib import Path

import pytest

from humanagain.opencode_config import (
    OpenCodeConfigError,
    active_opencode_model_spec,
    resolve_opencode_model,
    strip_jsonc,
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_strip_jsonc_handles_comments_and_trailing_commas():
    raw = '{\n  // comment\n  "a": 1, /* block */\n  "b": [1, 2,],\n  "c": "http://x // not a comment",\n}\n'
    data = json.loads(strip_jsonc(raw))
    assert data == {"a": 1, "b": [1, 2], "c": "http://x // not a comment"}


def test_resolve_model_from_v2_providers_jsonc(tmp_path):
    home = tmp_path / "home"
    _write(home / ".config/opencode/opencode.jsonc", '''
{
  // v2 config
  "providers": {
    "lithos": {
      "name": "Lithos AI",
      "package": "@opencode/ai/providers/openai-compatible",
      "settings": {"baseURL": "https://api.example/v1", "apiKey": "sk-inline"},
      "models": {
        "deepseek-ai/DeepSeek-V4.1-Flash-ultra": {"name": "DeepSeek"},
      },
    },
  },
}
''')
    r = resolve_opencode_model(
        "lithos/deepseek-ai/DeepSeek-V4.1-Flash-ultra",
        cwd=tmp_path,
        home=home,
        env={},
    )
    assert r.provider == "lithos"
    assert r.model == "deepseek-ai/DeepSeek-V4.1-Flash-ultra"
    assert r.base_url == "https://api.example/v1"
    assert r.api_key == "sk-inline"


def test_resolve_model_v1_model_id_mapping(tmp_path):
    home = tmp_path / "home"
    _write(home / ".config/opencode/opencode.json", json.dumps({
        "provider": {
            "gw": {
                "options": {"baseURL": "https://gw.example/v1", "apiKey": "k"},
                "models": {"alias": {"modelID": "vendor/real-model"}},
            }
        }
    }))
    r1 = resolve_opencode_model("gw/alias", cwd=tmp_path, home=home, env={})
    assert r1.model == "vendor/real-model"
    r2 = resolve_opencode_model("gw/vendor/real-model", cwd=tmp_path, home=home, env={})
    assert r2.model == "vendor/real-model"


def test_api_key_from_provider_env_and_auth_json(tmp_path):
    home = tmp_path / "home"
    _write(home / ".config/opencode/opencode.json", json.dumps({
        "providers": {
            "hive": {
                "env": ["HIVE_API_KEY"],
                "settings": {"baseURL": "https://hive.example/v1"},
                "models": {"m": {}},
            },
            "authed": {
                "settings": {"baseURL": "https://authed.example/v1", "apiKey": "{env:MISSING_VAR}"},
                "models": {"m": {}},
            },
            "keyless": {
                "settings": {"baseURL": "https://keyless.example/v1"},
                "models": {"m": {}},
            },
        }
    }))
    _write(home / ".local/share/opencode/auth.json", json.dumps({
        "authed": {"type": "api", "key": "auth-key"}
    }))
    assert resolve_opencode_model("hive/m", cwd=tmp_path, home=home, env={"HIVE_API_KEY": "hk"}).api_key == "hk"
    assert resolve_opencode_model("authed/m", cwd=tmp_path, home=home, env={}).api_key == "auth-key"
    with pytest.raises(OpenCodeConfigError):
        resolve_opencode_model("keyless/m", cwd=tmp_path, home=home, env={})


def test_project_config_overrides_global(tmp_path):
    home = tmp_path / "home"
    _write(home / ".config/opencode/opencode.jsonc", json.dumps({
        "providers": {"p": {"settings": {"baseURL": "https://old/v1", "apiKey": "old"}, "models": {"m": {}}}}
    }))
    project = tmp_path / "proj"
    _write(project / "opencode.jsonc", json.dumps({
        "providers": {"p": {"settings": {"baseURL": "https://new/v1", "apiKey": "new"}, "models": {"m": {}}}}
    }))
    r = resolve_opencode_model("p/m", cwd=project, home=home, env={})
    assert r.base_url == "https://new/v1" and r.api_key == "new"


def test_missing_provider_or_model_errors(tmp_path):
    home = tmp_path / "home"
    _write(home / ".config/opencode/opencode.json", json.dumps({
        "providers": {"p": {"settings": {"baseURL": "https://x/v1", "apiKey": "k"}, "models": {"m": {}}}}
    }))
    with pytest.raises(OpenCodeConfigError):
        resolve_opencode_model("nope/m", cwd=tmp_path, home=home, env={})
    with pytest.raises(OpenCodeConfigError):
        resolve_opencode_model("p/nope", cwd=tmp_path, home=home, env={})
    with pytest.raises(OpenCodeConfigError):
        resolve_opencode_model("no-slash", cwd=tmp_path, home=home, env={})


def test_active_opencode_model_spec_from_session():
    sessions = {"data": [
        {"id": "other", "model": {"providerID": "p", "id": "m"}},
        {"id": "ses_cur", "model": {"providerID": "lithos", "id": "deepseek-ai/model-x"}},
    ]}
    spec = active_opencode_model_spec(
        env={"OPENCODE_SESSION_ID": "ses_cur"},
        api_get=lambda path: sessions if path == "/api/session" else None,
    )
    assert spec == "lithos/deepseek-ai/model-x"
    assert active_opencode_model_spec(env={}, api_get=lambda path: sessions) is None
    assert active_opencode_model_spec(
        env={"OPENCODE_SESSION_ID": "missing"},
        api_get=lambda path: sessions,
    ) is None
    assert active_opencode_model_spec(
        env={"OPENCODE_SESSION_ID": "ses_cur"},
        api_get=lambda path: None,
    ) is None
