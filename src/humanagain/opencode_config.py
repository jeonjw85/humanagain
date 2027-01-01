import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping


class OpenCodeConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ResolvedModel:
    provider: str
    model: str
    base_url: str
    api_key: str


def strip_jsonc(text: str) -> str:
    """Remove // and /* */ comments and trailing commas outside JSON strings."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    esc = False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
            out.append(c)
            i += 1
            continue
        if text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j == -1 else j
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i)
            i = n if j == -1 else j + 2
            continue
        if c == ",":
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in "}]":
                i += 1
                continue
        out.append(c)
        i += 1
    return "".join(out)


def _config_paths(cwd: Path, home: Path) -> list[Path]:
    paths: list[Path] = []
    global_dir = home / ".config" / "opencode"
    paths.append(global_dir / "opencode.jsonc")
    paths.append(global_dir / "opencode.json")
    dirs: list[Path] = []
    p = cwd.resolve()
    while True:
        dirs.append(p)
        if p.parent == p:
            break
        p = p.parent
    for d in reversed(dirs):
        paths.append(d / "opencode.jsonc")
        paths.append(d / "opencode.json")
        paths.append(d / ".opencode" / "opencode.jsonc")
        paths.append(d / ".opencode" / "opencode.json")
    return [p for p in paths if p.is_file()]


def load_opencode_providers(
    cwd: Path | None = None,
    home: Path | None = None,
) -> dict[str, dict[str, Any]]:
    cwd = Path.cwd() if cwd is None else Path(cwd)
    home = Path.home() if home is None else Path(home)
    providers: dict[str, dict[str, Any]] = {}
    for path in _config_paths(cwd, home):
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(strip_jsonc(raw) if path.suffix == ".jsonc" else raw)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        for key in ("providers", "provider"):
            block = data.get(key)
            if not isinstance(block, dict):
                continue
            for pid, pv in block.items():
                if isinstance(pv, dict):
                    providers[pid] = pv
    return providers


def _resolve_api_key(
    pid: str,
    pv: Mapping[str, Any],
    settings: Mapping[str, Any],
    home: Path,
    env: Mapping[str, str],
) -> str | None:
    raw = settings.get("apiKey") or settings.get("api_key")
    if isinstance(raw, str) and raw.strip():
        m = re.fullmatch(r"\{env:([A-Za-z_][A-Za-z0-9_]*)\}", raw.strip())
        if m:
            value = env.get(m.group(1))
            if value:
                return value
        else:
            return raw
    env_list = pv.get("env")
    if isinstance(env_list, list):
        for var in env_list:
            if isinstance(var, str) and env.get(var):
                return env[var]
    auth_path = home / ".local" / "share" / "opencode" / "auth.json"
    if auth_path.is_file():
        try:
            auth = json.loads(auth_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            auth = {}
        entry = auth.get(pid) if isinstance(auth, dict) else None
        if isinstance(entry, dict) and isinstance(entry.get("key"), str) and entry["key"]:
            return entry["key"]
    return None


def resolve_opencode_model(
    spec: str,
    *,
    cwd: Path | None = None,
    home: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> ResolvedModel:
    env = os.environ if env is None else env
    home = Path.home() if home is None else Path(home)
    if "/" not in spec:
        raise OpenCodeConfigError(f"model spec must be <provider>/<model>: {spec!r}")
    pid, wanted = spec.split("/", 1)
    providers = load_opencode_providers(cwd=cwd, home=home)
    pv = providers.get(pid)
    if not isinstance(pv, dict):
        raise OpenCodeConfigError(f"provider not found in OpenCode config: {pid}")

    settings: dict[str, Any] = {}
    for key in ("settings", "options"):
        block = pv.get(key)
        if isinstance(block, dict):
            settings.update(block)
    base_url = settings.get("baseURL") or settings.get("baseUrl") or settings.get("base_url")
    if not isinstance(base_url, str) or not base_url.strip():
        raise OpenCodeConfigError(f"baseURL not found for provider {pid}")

    models = pv.get("models") if isinstance(pv.get("models"), dict) else {}
    model_id: str | None = None
    if wanted in models:
        mv = models[wanted]
        candidate = mv.get("modelID") if isinstance(mv, dict) else None
        model_id = candidate if isinstance(candidate, str) and candidate else wanted
    else:
        for key, mv in models.items():
            if isinstance(mv, dict) and mv.get("modelID") == wanted:
                model_id = wanted
                break
    if model_id is None:
        available = ", ".join(models) if models else "(none)"
        raise OpenCodeConfigError(f"model not found for provider {pid}: {wanted} (available: {available})")

    api_key = _resolve_api_key(pid, pv, settings, home, env)
    if not api_key:
        raise OpenCodeConfigError(f"apiKey not found for provider {pid} (config/env/auth.json)")
    return ResolvedModel(provider=pid, model=model_id, base_url=base_url, api_key=api_key)


def _opencode_api_get(path: str) -> Any:
    try:
        res = subprocess.run(
            ["opencode", "api", "get", path],
            capture_output=True,
            text=True,
            timeout=8,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0 or not res.stdout.strip():
        return None
    try:
        return json.loads(res.stdout)
    except ValueError:
        return None


def active_opencode_model_spec(
    env: Mapping[str, str] | None = None,
    api_get: Callable[[str], Any] | None = None,
) -> str | None:
    env = os.environ if env is None else env
    sid = env.get("OPENCODE_SESSION_ID")
    if not sid:
        return None
    getter = _opencode_api_get if api_get is None else api_get
    data = getter("/api/session")
    sessions = data.get("data") if isinstance(data, dict) else data
    if not isinstance(sessions, list):
        return None
    for session in sessions:
        if not isinstance(session, dict) or session.get("id") != sid:
            continue
        model = session.get("model") or {}
        pid = model.get("providerID")
        mid = model.get("id")
        if isinstance(pid, str) and pid and isinstance(mid, str) and mid:
            return f"{pid}/{mid}"
    return None
