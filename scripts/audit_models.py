"""Audit local AI models (C:\\dev\\models, LM Studio, Hugging Face cache) against Homebase code."""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODELS_DIR = Path("C:/dev/models")
BACKEND_MODEL_MODULES = ("asr", "ocr", "diarize", "voiceprint")
MODEL_FILE_EXTS = {".onnx", ".xml", ".bin", ".gguf", ".model"}


def _human_size(size_bytes: int) -> str:
    value = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{int(value)} B" if unit == "B" else f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{size_bytes} B"


def _dir_stats(path: Path) -> tuple[int, int, dict[str, int]]:
    total_bytes = 0
    file_count = 0
    ext_counts: dict[str, int] = {}
    if not path.is_dir():
        return 0, 0, ext_counts
    for root, _, files in os.walk(path):
        root_path = Path(root)
        for name in files:
            fp = root_path / name
            try:
                total_bytes += fp.stat().st_size
            except OSError:
                pass
            file_count += 1
            ext = fp.suffix.lower()
            if ext in MODEL_FILE_EXTS:
                ext_counts[ext] = ext_counts.get(ext, 0) + 1
    return total_bytes, file_count, ext_counts


def _default_models_root() -> Path:
    shared = os.environ.get("LOCAL_AI_MODELS", "").strip()
    if shared:
        return Path(shared).expanduser()
    return DEFAULT_MODELS_DIR


def _default_hf_cache() -> Path:
    hub_cache = os.environ.get("HF_HUB_CACHE", "").strip()
    if hub_cache:
        return Path(hub_cache).expanduser()
    hf_home = os.environ.get("HF_HOME", "").strip()
    if hf_home:
        return Path(hf_home).expanduser() / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def _extract_last_str_constant(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        for val in reversed(node.values):
            found = _extract_last_str_constant(val)
            if found is not None:
                return found
    return None


def _parse_config_model_dirs(config_path: Path) -> dict[str, dict[str, str]]:
    tree = ast.parse(config_path.read_text(encoding="utf-8"), filename=str(config_path))
    result: dict[str, dict[str, str]] = {}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or not node.name.endswith("_model_dir"):
            continue
        for sub in ast.walk(node):
            if (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Name)
                and sub.func.id == "_model_dir"
                and len(sub.args) == 3
                and all(
                    isinstance(a, ast.Constant) and isinstance(a.value, str) for a in sub.args
                )
            ):
                result[node.name] = {
                    "env_var": sub.args[0].value,
                    "fallback_env_var": sub.args[1].value,
                    "dir_name": sub.args[2].value,
                }
                break
    return result


def _parse_backend_module(
    module_name: str,
    module_path: Path,
    dir_map: dict[str, dict[str, str]],
) -> dict[str, Any]:
    tree = ast.parse(module_path.read_text(encoding="utf-8"), filename=str(module_path))
    constants: dict[str, Any] = {}
    typhoon_model: str | None = None

    for node in tree.body:
        target_name: str | None = None
        value_node: ast.AST | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            if isinstance(node.targets[0], ast.Name):
                target_name = node.targets[0].id
                value_node = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_name = node.target.id
            value_node = node.value

        if not target_name or value_node is None:
            continue

        if target_name in {
            "MODEL_REPO",
            "MODEL_REVISION",
            "MODEL_NAME",
            "MODEL_FILES",
            "VAD_REPO",
            "VAD_REVISION",
            "VAD_FILES",
            "VAD_SUBDIR",
        }:
            try:
                constants[target_name] = ast.literal_eval(value_node)
            except (ValueError, SyntaxError):
                pass
        elif target_name == "TYPHOON_MODEL":
            typhoon_model = _extract_last_str_constant(value_node)

    dir_func: str | None = None
    for sub in ast.walk(tree):
        if (
            isinstance(sub, ast.Attribute)
            and isinstance(sub.value, ast.Name)
            and sub.value.id == "config"
            and sub.attr in dir_map
        ):
            dir_func = sub.attr
            break

    dir_info = dir_map.get(dir_func or "", {})
    model_files = constants.get("MODEL_FILES")
    vad_files = constants.get("VAD_FILES")

    return {
        "module": module_name,
        "source_file": f"backend/app/{module_name}.py",
        "dir_func": dir_func,
        "dir_name": dir_info.get("dir_name"),
        "env_var": dir_info.get("env_var"),
        "fallback_env_var": dir_info.get("fallback_env_var"),
        "model_repo": constants.get("MODEL_REPO"),
        "model_revision": constants.get("MODEL_REVISION"),
        "model_name": constants.get("MODEL_NAME"),
        "model_files": list(model_files.keys()) if isinstance(model_files, dict) else [],
        "vad_repo": constants.get("VAD_REPO"),
        "vad_revision": constants.get("VAD_REVISION"),
        "vad_subdir": constants.get("VAD_SUBDIR"),
        "vad_files": list(vad_files.keys()) if isinstance(vad_files, dict) else [],
        "typhoon_model": typhoon_model,
    }


def _inspect_backend_bindings(models_root: Path) -> list[dict[str, Any]]:
    config_path = REPO_ROOT / "backend" / "app" / "config.py"
    dir_map = _parse_config_model_dirs(config_path)
    bindings: list[dict[str, Any]] = []

    for mod in BACKEND_MODEL_MODULES:
        mod_path = REPO_ROOT / "backend" / "app" / f"{mod}.py"
        if not mod_path.is_file():
            continue
        info = _parse_backend_module(mod, mod_path, dir_map)

        env_override = ""
        for key in (info["env_var"], info["fallback_env_var"]):
            if key and os.environ.get(key, "").strip():
                env_override = os.environ[key].strip()
                break

        if env_override:
            resolved_dir = Path(env_override).expanduser()
        elif info["dir_name"]:
            resolved_dir = models_root / info["dir_name"]
        else:
            resolved_dir = models_root

        required_files = list(info["model_files"])
        vad_subdir = info["vad_subdir"]
        for rel in info["vad_files"]:
            required_files.append(f"{vad_subdir}/{rel}" if vad_subdir else rel)

        missing = [rel for rel in required_files if not (resolved_dir / rel).is_file()]
        size_bytes, file_count, _ = _dir_stats(resolved_dir)

        info["resolved_dir"] = str(resolved_dir)
        info["dir_exists"] = resolved_dir.is_dir()
        info["required_count"] = len(required_files)
        info["missing_files"] = missing
        info["status"] = "READY" if info["dir_exists"] and not missing else "MISSING"
        info["size_bytes"] = size_bytes
        info["file_count"] = file_count
        bindings.append(info)

    return bindings


def _scan_models_dir(
    models_root: Path,
    dir_to_module: dict[str, str],
) -> dict[str, Any]:
    if not models_root.is_dir():
        return {"root": str(models_root), "exists": False, "entries": [], "total_bytes": 0}

    entries: list[dict[str, Any]] = []
    total_bytes = 0
    for entry in sorted(models_root.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir():
            continue
        size_bytes, file_count, ext_counts = _dir_stats(entry)
        total_bytes += size_bytes
        used_mod = dir_to_module.get(entry.name)
        entries.append(
            {
                "name": entry.name,
                "path": str(entry),
                "size_bytes": size_bytes,
                "file_count": file_count,
                "ext_counts": ext_counts,
                "status": "USED" if used_mod else "ORPHAN",
                "used_by": f"backend/app/{used_mod}.py" if used_mod else None,
            }
        )

    return {
        "root": str(models_root),
        "exists": True,
        "entries": entries,
        "total_bytes": total_bytes,
    }


def _fetch_loaded_lms_models() -> tuple[bool, set[str]]:
    raw_url = (
        os.environ.get("HOMEBASE_LMSTUDIO_URL", "").strip()
        or os.environ.get("PLAINMARK_LMSTUDIO_URL", "").strip()
        or "http://127.0.0.1:1234/v1/chat/completions"
    )
    parsed = urllib.parse.urlparse(raw_url)
    base = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""
    if not base:
        return False, set()
    models_url = f"{base}/v1/models"
    try:
        with urllib.request.urlopen(models_url, timeout=1.5) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (OSError, urllib.error.URLError, ValueError):
        return False, set()

    loaded: set[str] = set()
    for item in payload.get("data", []) if isinstance(payload, dict) else []:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            loaded.add(item["id"])
    return True, loaded


def _scan_lmstudio(
    typhoon_refs: list[tuple[str, str]],
    *,
    skip: bool,
) -> dict[str, Any]:
    if skip:
        return {
            "skipped": True,
            "cli_found": False,
            "server_running": False,
            "models": [],
            "error": None,
        }

    lms_exe = shutil.which("lms")
    if not lms_exe:
        return {
            "skipped": False,
            "cli_found": False,
            "server_running": False,
            "models": [],
            "error": "lms CLI not found in PATH",
        }

    server_running, loaded_ids = _fetch_loaded_lms_models()
    try:
        proc = subprocess.run(
            [lms_exe, "ls", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "skipped": False,
            "cli_found": True,
            "server_running": server_running,
            "models": [],
            "error": str(exc),
        }

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip() or f"exit code {proc.returncode}"
        return {
            "skipped": False,
            "cli_found": True,
            "server_running": server_running,
            "models": [],
            "error": err,
        }

    stdout = proc.stdout or ""
    start = stdout.find("[")
    end = stdout.rfind("]")
    if start == -1 or end == -1 or end < start:
        return {
            "skipped": False,
            "cli_found": True,
            "server_running": server_running,
            "models": [],
            "error": "Could not parse JSON array from `lms ls --json`",
        }

    try:
        raw_models = json.loads(stdout[start : end + 1])
    except json.JSONDecodeError as exc:
        return {
            "skipped": False,
            "cli_found": True,
            "server_running": server_running,
            "models": [],
            "error": f"Invalid JSON from lms: {exc}",
        }

    models: list[dict[str, Any]] = []
    for item in raw_models:
        if not isinstance(item, dict):
            continue
        key = str(item.get("modelKey") or "")
        quant = item.get("quantization")
        quant_name = quant.get("name") if isinstance(quant, dict) else None
        refs = [src for src, model_id in typhoon_refs if model_id == key]
        models.append(
            {
                "model_key": key,
                "type": item.get("type") or "",
                "params": item.get("paramsString") or "",
                "quant": quant_name or "",
                "vision": bool(item.get("vision")),
                "size_bytes": int(item.get("sizeBytes") or 0),
                "loaded": key in loaded_ids,
                "used_by": ", ".join(refs) if refs else None,
            }
        )

    return {
        "skipped": False,
        "cli_found": True,
        "server_running": server_running,
        "models": models,
        "error": None,
    }


def _scan_hf_cache(
    hf_cache_dir: Path,
    repo_to_modules: dict[str, list[str]],
) -> dict[str, Any]:
    if not hf_cache_dir.is_dir():
        return {"root": str(hf_cache_dir), "exists": False, "entries": [], "total_bytes": 0}

    repo_lookup = {k.lower(): (k, v) for k, v in repo_to_modules.items()}
    entries: list[dict[str, Any]] = []
    total_bytes = 0

    for entry in sorted(hf_cache_dir.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir() or not entry.name.startswith("models--"):
            continue
        raw_name = entry.name[len("models--") :]
        parts = raw_name.split("--", 1)
        repo_id = f"{parts[0]}/{parts[1]}" if len(parts) == 2 else raw_name
        size_bytes, file_count, _ = _dir_stats(entry)
        total_bytes += size_bytes
        matched = repo_lookup.get(repo_id.lower())
        entries.append(
            {
                "repo_id": repo_id,
                "dir_name": entry.name,
                "size_bytes": size_bytes,
                "file_count": file_count,
                "status": "MATCHED" if matched else "ORPHAN",
                "used_by": (
                    ", ".join(f"backend/app/{m}.py" for m in matched[1]) if matched else None
                ),
            }
        )

    return {
        "root": str(hf_cache_dir),
        "exists": True,
        "entries": entries,
        "total_bytes": total_bytes,
    }


def _parse_backend_catalog(summarize_path: Path) -> dict[str, dict[str, Any]]:
    tree = ast.parse(summarize_path.read_text(encoding="utf-8"), filename=str(summarize_path))
    raw_catalog: dict[str, Any] | None = None
    for node in tree.body:
        target_name: str | None = None
        value_node: ast.AST | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            if isinstance(node.targets[0], ast.Name):
                target_name = node.targets[0].id
                value_node = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_name = node.target.id
            value_node = node.value
        if target_name == "PROVIDER_CATALOG" and value_node is not None:
            evaluated = ast.literal_eval(value_node)
            if isinstance(evaluated, dict):
                raw_catalog = evaluated
            break

    if not raw_catalog:
        return {}

    out: dict[str, dict[str, Any]] = {}
    for pid, entry in raw_catalog.items():
        if not isinstance(entry, dict):
            continue
        models = [
            m["id"]
            for m in entry.get("models", [])
            if isinstance(m, dict) and isinstance(m.get("id"), str)
        ]
        out[str(pid)] = {
            "defaultModel": str(entry.get("defaultModel") or ""),
            "heavyModel": str(entry.get("heavyModel") or ""),
            "models": models,
        }
    return out


def _extract_bracket_block(text: str, open_idx: int) -> str:
    if open_idx < 0 or open_idx >= len(text) or text[open_idx] != "[":
        return ""
    depth = 0
    in_quote: str | None = None
    escape = False
    for pos in range(open_idx, len(text)):
        ch = text[pos]
        if in_quote:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == in_quote:
                in_quote = None
            continue
        if ch in {"'", '"', "`"}:
            in_quote = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return text[open_idx + 1 : pos]
    return ""


def _split_top_level_objects(block: str) -> list[str]:
    objs: list[str] = []
    depth = 0
    start = -1
    in_quote: str | None = None
    escape = False
    for pos, ch in enumerate(block):
        if in_quote:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == in_quote:
                in_quote = None
            continue
        if ch in {"'", '"', "`"}:
            in_quote = ch
        elif ch == "{":
            if depth == 0:
                start = pos
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start != -1:
                objs.append(block[start : pos + 1])
                start = -1
    return objs


def _parse_frontend_catalog(catalog_path: Path) -> dict[str, dict[str, Any]]:
    text = catalog_path.read_text(encoding="utf-8")
    catalog_match = re.search(r"\bAI_PROVIDER_CATALOG\b[^=]*=\s*\[", text)
    array_block = _extract_bracket_block(text, catalog_match.end() - 1) if catalog_match else ""
    if not array_block:
        return {}

    out: dict[str, dict[str, Any]] = {}
    for obj in _split_top_level_objects(array_block):
        id_match = re.search(r"\bid:\s*'([^']*)'", obj)
        if not id_match:
            continue
        pid = id_match.group(1)
        default_m = re.search(r"\bdefaultModel:\s*'([^']*)'", obj)
        heavy_m = re.search(r"\bheavyModel:\s*'([^']*)'", obj)
        models_match = re.search(r"\bmodels\s*:\s*\[", obj)
        models_block = _extract_bracket_block(obj, models_match.end() - 1) if models_match else ""
        model_ids = re.findall(r"\bid:\s*'([^']*)'", models_block)
        out[pid] = {
            "defaultModel": default_m.group(1) if default_m else "",
            "heavyModel": heavy_m.group(1) if heavy_m else "",
            "models": model_ids,
        }
    return out


def _compare_ai_catalogs() -> dict[str, Any]:
    backend_path = REPO_ROOT / "backend" / "app" / "summarize.py"
    frontend_path = REPO_ROOT / "src" / "lib" / "aiCatalog.ts"
    backend = _parse_backend_catalog(backend_path)
    frontend = _parse_frontend_catalog(frontend_path)

    diffs: list[str] = []
    all_providers = sorted(set(backend) | set(frontend))
    providers_summary: list[dict[str, Any]] = []

    for pid in all_providers:
        b_entry = backend.get(pid)
        f_entry = frontend.get(pid)
        if b_entry is None:
            diffs.append(f"Provider `{pid}` exists only in src/lib/aiCatalog.ts")
            providers_summary.append({"id": pid, "status": "FRONTEND_ONLY", "model_count": 0})
            continue
        if f_entry is None:
            diffs.append(f"Provider `{pid}` exists only in backend/app/summarize.py")
            providers_summary.append({"id": pid, "status": "BACKEND_ONLY", "model_count": 0})
            continue

        provider_diffs: list[str] = []
        if b_entry["defaultModel"] != f_entry["defaultModel"]:
            provider_diffs.append(
                f"defaultModel backend={b_entry['defaultModel']!r} "
                f"vs frontend={f_entry['defaultModel']!r}"
            )
        if b_entry["heavyModel"] != f_entry["heavyModel"]:
            provider_diffs.append(
                f"heavyModel backend={b_entry['heavyModel']!r} "
                f"vs frontend={f_entry['heavyModel']!r}"
            )
        if b_entry["models"] != f_entry["models"]:
            provider_diffs.append(
                f"models backend={b_entry['models']} vs frontend={f_entry['models']}"
            )

        diffs.extend(f"`{pid}`: {msg}" for msg in provider_diffs)
        providers_summary.append(
            {
                "id": pid,
                "status": "DIFF" if provider_diffs else "SYNCED",
                "model_count": len(b_entry["models"]),
                "default_model": b_entry["defaultModel"],
                "heavy_model": b_entry["heavyModel"],
            }
        )

    return {
        "synced": not diffs and bool(backend) and bool(frontend),
        "backend_count": len(backend),
        "frontend_count": len(frontend),
        "providers": providers_summary,
        "diffs": diffs,
    }


def build_report(
    *,
    models_root: Path,
    hf_cache_dir: Path,
    no_lms: bool,
) -> dict[str, Any]:
    bindings = _inspect_backend_bindings(models_root)

    dir_to_module: dict[str, str] = {}
    repo_to_modules: dict[str, list[str]] = {}
    typhoon_refs: list[tuple[str, str]] = []

    for b in bindings:
        if b["dir_name"]:
            dir_to_module[b["dir_name"]] = b["module"]
        for repo in (b["model_repo"], b["vad_repo"]):
            if repo:
                repo_to_modules.setdefault(repo, [])
                if b["module"] not in repo_to_modules[repo]:
                    repo_to_modules[repo].append(b["module"])
        if b["typhoon_model"]:
            typhoon_refs.append((f"{b['source_file']} (TYPHOON_MODEL)", b["typhoon_model"]))

    models_dir = _scan_models_dir(models_root, dir_to_module)
    lmstudio = _scan_lmstudio(typhoon_refs, skip=no_lms)
    hf_cache = _scan_hf_cache(hf_cache_dir, repo_to_modules)
    catalog_parity = _compare_ai_catalogs()

    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "repo_root": str(REPO_ROOT),
        "backend_bindings": bindings,
        "models_dir": models_dir,
        "lmstudio": lmstudio,
        "hf_cache": hf_cache,
        "catalog_parity": catalog_parity,
    }


def format_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    bindings = report["backend_bindings"]
    models_dir = report["models_dir"]
    lms = report["lmstudio"]
    hf = report["hf_cache"]
    parity = report["catalog_parity"]

    ready_count = sum(1 for b in bindings if b["status"] == "READY")
    missing_count = len(bindings) - ready_count
    orphan_dirs = [e for e in models_dir["entries"] if e["status"] == "ORPHAN"]
    orphan_hf = [e for e in hf["entries"] if e["status"] == "ORPHAN"]
    lms_total = sum(m["size_bytes"] for m in lms["models"])

    lines.append("# Homebase Local Models Audit")
    lines.append("")
    lines.append(f"- Generated: `{report['generated_at']}`")
    lines.append(
        f"- Backend bindings: **{ready_count}/{len(bindings)} READY**"
        + (f" ({missing_count} MISSING)" if missing_count else "")
    )
    lines.append(
        f"- `{models_dir['root']}`: {len(models_dir['entries'])} dirs "
        f"({_human_size(models_dir['total_bytes'])}), "
        f"**{len(orphan_dirs)} orphan**"
        + (f" ({_human_size(sum(e['size_bytes'] for e in orphan_dirs))})" if orphan_dirs else "")
    )
    if lms["skipped"]:
        lines.append("- LM Studio: skipped (`--no-lms`)")
    elif lms["error"]:
        lines.append(f"- LM Studio: error (`{lms['error']}`)")
    else:
        server_state = "running" if lms["server_running"] else "stopped"
        lines.append(
            f"- LM Studio: {len(lms['models'])} models ({_human_size(lms_total)}), "
            f"server {server_state}"
        )
    lines.append(
        f"- Hugging Face cache (`{hf['root']}`): {len(hf['entries'])} repos "
        f"({_human_size(hf['total_bytes'])}), **{len(orphan_hf)} orphan**"
    )
    lines.append(
        f"- AI catalog parity (`summarize.py` <-> `aiCatalog.ts`): "
        f"**{'SYNCED' if parity['synced'] else 'OUT OF SYNC'}** "
        f"({parity['backend_count']} providers)"
    )

    lines.append("")
    lines.append("## 1. Backend Local Model Bindings (`backend/app/`)")
    lines.append("")
    lines.append("| Module | Folder | Repo / Model | Files | Size | Status |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for b in bindings:
        repo_parts = []
        if b["model_repo"]:
            rev = f"@{b['model_revision'][:8]}" if b["model_revision"] else ""
            repo_parts.append(f"`{b['model_repo']}{rev}`")
        if b["vad_repo"]:
            repo_parts.append(f"+ `{b['vad_repo']}`")
        repo_col = " ".join(repo_parts) or "-"
        present = b["required_count"] - len(b["missing_files"])
        files_col = f"{present}/{b['required_count']}"
        status_col = b["status"]
        if b["missing_files"]:
            status_col += f" ({', '.join(b['missing_files'])})"
        lines.append(
            f"| `{b['source_file']}` | `{b['dir_name'] or '-'}` | {repo_col} | "
            f"{files_col} | {_human_size(b['size_bytes'])} | {status_col} |"
        )

    lines.append("")
    lines.append(f"## 2. `{models_dir['root']}` Inventory")
    lines.append("")
    if not models_dir["exists"]:
        lines.append(f"_Directory not found: `{models_dir['root']}`_")
    elif not models_dir["entries"]:
        lines.append("_No model directories found._")
    else:
        lines.append("| Folder | Size | Files | Key Weights | Status | Code Reference |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for e in models_dir["entries"]:
            exts = ", ".join(f"{k}:{v}" for k, v in sorted(e["ext_counts"].items())) or "-"
            ref = f"`{e['used_by']}`" if e["used_by"] else "-"
            lines.append(
                f"| `{e['name']}` | {_human_size(e['size_bytes'])} | {e['file_count']} | "
                f"{exts} | {e['status']} | {ref} |"
            )

    lines.append("")
    lines.append("## 3. LM Studio (`lms ls`)")
    lines.append("")
    if lms["skipped"]:
        lines.append("_Skipped via `--no-lms`._")
    elif lms["error"]:
        lines.append(f"_Unavailable: {lms['error']}_")
    elif not lms["models"]:
        lines.append("_No models installed in LM Studio._")
    else:
        lines.append(
            "| Model Key | Type | Params / Quant | Vision | Size | Loaded | Code Reference |"
        )
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for m in lms["models"]:
            pq = "/".join(p for p in (m["params"], m["quant"]) if p) or "-"
            vis = "yes" if m["vision"] else "no"
            loaded = "yes" if m["loaded"] else "no"
            ref = f"`{m['used_by']}`" if m["used_by"] else "-"
            lines.append(
                f"| `{m['model_key']}` | {m['type']} | {pq} | {vis} | "
                f"{_human_size(m['size_bytes'])} | {loaded} | {ref} |"
            )

    lines.append("")
    lines.append(f"## 4. Hugging Face Cache (`{hf['root']}`)")
    lines.append("")
    if not hf["exists"]:
        lines.append(f"_Cache directory not found: `{hf['root']}`_")
    elif not hf["entries"]:
        lines.append("_No cached `models--*` repositories._")
    else:
        lines.append("| Repo | Size | Files | Status | Code Reference |")
        lines.append("| --- | --- | --- | --- | --- |")
        for e in hf["entries"]:
            ref = f"`{e['used_by']}`" if e["used_by"] else "-"
            lines.append(
                f"| `{e['repo_id']}` | {_human_size(e['size_bytes'])} | {e['file_count']} | "
                f"{e['status']} | {ref} |"
            )

    lines.append("")
    lines.append(
        "## 5. AI Provider Catalog Parity (`backend/app/summarize.py` vs `src/lib/aiCatalog.ts`)"
    )
    lines.append("")
    lines.append("| Provider | Default Model | Heavy Model | Models | Status |")
    lines.append("| --- | --- | --- | --- | --- |")
    for p in parity["providers"]:
        d_mod = f"`{p.get('default_model')}`" if p.get("default_model") else "-"
        h_mod = f"`{p.get('heavy_model')}`" if p.get("heavy_model") else "-"
        lines.append(f"| `{p['id']}` | {d_mod} | {h_mod} | {p['model_count']} | {p['status']} |")
    if parity["diffs"]:
        lines.append("")
        lines.append("Differences:")
        for d in parity["diffs"]:
            lines.append(f"- {d}")

    return "\n".join(lines) + "\n"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="Audit local AI models and compare them against Homebase backend/src usage."
    )
    parser.add_argument(
        "--models-dir",
        type=Path,
        default=_default_models_root(),
        help="Shared local models directory (default: LOCAL_AI_MODELS env or C:\\dev\\models)",
    )
    parser.add_argument(
        "--hf-cache",
        type=Path,
        default=_default_hf_cache(),
        help="Hugging Face hub cache directory",
    )
    parser.add_argument("--no-lms", action="store_true", help="Skip `lms ls` check")
    parser.add_argument("--json", action="store_true", help="Output raw JSON instead of Markdown")
    parser.add_argument("--out", type=Path, help="Write report to file in addition to stdout")
    args = parser.parse_args()

    report = build_report(
        models_root=args.models_dir.expanduser(),
        hf_cache_dir=args.hf_cache.expanduser(),
        no_lms=args.no_lms,
    )
    output = (
        json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        if args.json
        else format_markdown(report)
    )

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(output, encoding="utf-8")

    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
