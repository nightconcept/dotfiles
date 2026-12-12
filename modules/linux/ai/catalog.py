"""Shared local LLM catalog for terra."""

from __future__ import annotations

import grp
import json
import shlex
from typing import Any

from modules.linux.ai.versions import VERSIONS

MODEL_DIR = "/mnt/storage/llm-models"
LLAMA_CPP_SERVER = "/opt/llama-cpp/llama-server"
# Strata serves Qwen3.8 Flash Next IQ2_XS as a non-default option. modules/linux/ai/strata/
# clones it, builds the engine, fetches each "strata" entry's shards, and writes its config.
STRATA_REPO = VERSIONS["strata"]["repo"]
# Build this release's source for terra's R9700 (gfx1201), rather than using an older
# packaged Qwen engine. Rerun comparisons on the same build after changing this pin.
STRATA_TAG = VERSIONS["strata"]["release"]
STRATA_COMMIT = VERSIONS["strata"]["commit"]
STRATA_DIR = "/home/danny/git/Strata"
# v0.2.x keeps the server and its Python environment under terminal/.
STRATA_TERMINAL_DIR = f"{STRATA_DIR}/terminal"
STRATA_PYTHON = f"{STRATA_TERMINAL_DIR}/.venv/bin/python"
# The engine geometry is fixed at build time, so each geometry has its own build directory.
STRATA_BUILDS = {
    "flash_next": f"{STRATA_DIR}/build-hip-flashnext",
}
STRATA_ALLOWED_HOSTS = "terra,terra.nclabs.net,192.168.1.111"
STRATA_DATA_DIR = f"{MODEL_DIR}/Strata-data"
QFN_PACK = f"{STRATA_DATA_DIR}/packs/iq2_xs"
QFN_GGUF = f"{STRATA_DATA_DIR}/models/IQ2_XS/Qwen3.8-Flash-Next-GSQ-RCO-IQ2_XS"

# Radiance serves Qwen4-35B-A3B from its Docker image (modules/linux/ai/radiance.py). The image
# brings its own ROCm userland; the host gives /dev/kfd and /dev/dri. memlock is unlimited in the
# container because the 19 GiB PLE n-gram table and the token embedding are pinned in host RAM.
RADIANCE = VERSIONS["radiance"]
RADIANCE_MODEL_DIR = f"{MODEL_DIR}/radiance"
RADIANCE_CONFIG_DIR = "/etc/radiance"
RADIANCE_CONTAINER = "radiance-qwen4"
# Radiance reads its port from its YAML only, so llama-swap proxies to this fixed port.
RADIANCE_PORT = 8060

# Measured 2026-12-09 (docs/ai.md, Radiance tuning): Radiance 2.7.0 with davetha's IQ4R-V4 +
# DFlash2 container decodes at ~245 t/s single-stream (Strata v0.2.26 Q4: 90) and ties it on
# EdeaBench (composite 85.4 vs 85.1).
DEFAULT_MODEL_ID = "qwen4-35b-a3b"
DEFAULT_CONTEXT = 262144
BENCHMARK_MODEL_IDS: list[str] = []


def strata_cmd(config_name: str) -> str:
    """Return the llama-swap command that serves one Strata config."""
    return (
        f"env -u LD_LIBRARY_PATH STRATA_ALLOWED_HOSTS={STRATA_ALLOWED_HOSTS} "
        f"sh -c 'cd {STRATA_DIR} && exec {STRATA_PYTHON} "
        f"terminal/serve/server.py --engine strata --config {config_name} --port ${{PORT}}'"
    )


def _gid(name: str, default: int) -> int:
    """Return a host group's id; the container has no names for terra's video/render groups."""
    try:
        return grp.getgrnam(name).gr_gid
    except KeyError:
        return default


def radiance_cmd(config_name: str) -> str:
    """Return the llama-swap command that serves one Radiance YAML config in Docker.

    A container left over from a crash would hold the name and the card, so it is removed first.
    `exec` keeps docker in the foreground, so llama-swap's stop signal reaches the container.
    """
    run = [
        "docker",
        "run",
        "--rm",
        "--name",
        RADIANCE_CONTAINER,
        "--network",
        "host",
        "--ulimit",
        "memlock=-1:-1",
        "--device",
        "/dev/kfd",
        "--device",
        "/dev/dri",
        "--security-opt",
        "seccomp=unconfined",
        "--group-add",
        str(_gid("video", 44)),
        "--group-add",
        str(_gid("render", 993)),
        "-v",
        f"{RADIANCE_MODEL_DIR}:/models:ro",
        "-v",
        f"{RADIANCE_CONFIG_DIR}:/configs:ro",
        RADIANCE["image"],
        "--config",
        f"/configs/{config_name}",
    ]
    return f"sh -c 'docker rm -f {RADIANCE_CONTAINER} >/dev/null 2>&1; exec {shlex.join(run)}'"


def render_radiance_config(model: dict[str, Any]) -> str:
    """Return the Radiance YAML for a catalog entry that has a "radiance" key."""
    rad = model["radiance"]
    lines = [
        "# Managed by dotfiles (modules/linux/ai/catalog.py).",
        "# Tuning and benchmarks: dotfiles docs/ai.md, Radiance tuning.",
        f"server: {{host: 127.0.0.1, port: {RADIANCE_PORT}}}",
        f"memory: {{gpu-headroom-mib: {rad['gpu_headroom_mib']}}}",
        "models:",
        f"  {model['id']}:",
        f"    model: /models/{rad['path']}",
    ]
    lines += [f"    {key}: {value}" for key, value in rad["settings"].items()]
    return "\n".join(lines) + "\n"


MODEL_CATALOG: list[dict[str, Any]] = [
    {
        # Radiance needs the whole GPU (29 GB VRAM) and ~25 GB of pinned host RAM; llama-swap runs
        # one model at a time. Rotom knows the container as the radiance-qwen4 GPU tenant.
        "id": "qwen4-35b-a3b",
        "files": [],
        "cmd": radiance_cmd("qwen4-35b-a3b.yaml"),
        "cmd_stop": f"docker stop -t 30 {RADIANCE_CONTAINER}",
        "proxy": f"http://127.0.0.1:{RADIANCE_PORT}",
        "check_endpoint": "/v1/models",
        "aliases": ["qwen4-35b-a3b-iq4r-df2"],
        "context": DEFAULT_CONTEXT,
        "radiance": {
            "repo_id": RADIANCE["qwen4"]["repo_id"],
            "revision": RADIANCE["qwen4"]["revision"],
            "sha256": RADIANCE["qwen4"]["sha256"],
            "path": f"iq4r-v4-df2/{RADIANCE['qwen4']['filename']}",
            "config": f"{RADIANCE_CONFIG_DIR}/qwen4-35b-a3b.yaml",
            "gpu_headroom_mib": 768,
            # Bench sweep (docs/ai.md): adaptive DFlash2 beat fixed depths and MTP; 8 seqs lifts the
            # 8-stream aggregate from 425 to 588 t/s; 262K context backs 3.5 full sessions.
            "settings": {
                "tp": 1,
                "kv-cache-dtype": "i8",
                "max-num-seqs": 8,
                "max-model-len": DEFAULT_CONTEXT,
                "prefix-cache-mib": 2048,
                "checkpoint-slots": 32,
                "draft-window": "adaptive",
                # Qwen4 ends ~1 in 3 long thinking turns with no answer (docs/ai.md, Thinking
                # budget); forcing </think> at 12K tokens stopped it in 18 of 18 replays.
                "thinking-token-budget": 12288,
            },
        },
    },
    {
        # Not the default: Qwen4 on Radiance replaced it (EdeaBench 84.6 vs 85.4 at 98 vs 177 t/s).
        # Strata needs the whole GPU; llama-swap stops Radiance before starting it.
        # LD_LIBRARY_PATH is cleared so the unit's libraries do not shadow Strata's.
        # Strata refuses unknown Host headers, and llama-swap passes the client's through.
        "id": "qwen3.8-flash-next-iq2_xs",
        "files": [],
        "cmd": strata_cmd("strata-iq2_xs.json"),
        "aliases": ["qfn"],
        "context": 131072,
        "strata": {
            "geometry": "flash_next",
            "config": f"{STRATA_DIR}/strata-iq2_xs.json",
            # The model files stay where they are; the module never downloads or moves them.
            "shards": [],
            "required_paths": [
                QFN_PACK,
                f"{QFN_GGUF}-00001-of-00002.gguf",
                f"{QFN_GGUF}-00002-of-00002.gguf",
                f"{STRATA_DATA_DIR}/mtp/rt",
                f"{STRATA_TERMINAL_DIR}/data/expert-profile.bin",
            ],
            "server_config": {
                "args": [
                    "--pack",
                    QFN_PACK,
                    "--native",
                    f"{QFN_GGUF}-00001-of-00002.gguf",
                    "--ple-gguf",
                    f"{QFN_GGUF}-00002-of-00002.gguf",
                    "--expert-profile",
                    f"{STRATA_TERMINAL_DIR}/data/expert-profile.bin",
                    "--expert-cache",
                    "auto",
                    "--prefill",
                    "auto",
                    "--spec",
                    "4",
                    "--spec-min-p",
                    "0.5",
                    "--mtp",
                    f"{STRATA_DATA_DIR}/mtp/rt",
                    "--max-context",
                    "131072",
                    "--kv",
                    "int8",
                    "--kv-resident",
                    "32768",
                ],
                "tokenizer": f"{QFN_PACK}/tokenizer",
                "model_name": "qwen3.8-flash-next-iq2_xs",
                "log": f"{STRATA_DIR}/strata-iq2_xs.log",
                "drafting": "mtp",
            },
        },
    },
]


def catalog_entries() -> list[dict[str, Any]]:
    """Return flattened file entries for deployment."""
    entries: list[dict[str, Any]] = []
    for model in MODEL_CATALOG:
        for filename in model["files"]:
            entry: dict[str, Any] = {"filename": filename}
            if "repo_id" in model:
                entry["repo_id"] = model["repo_id"]
            if "local_sources" in model and filename in model["local_sources"]:
                entry["local_source"] = model["local_sources"][filename]
            entries.append(entry)
    return entries


def render_llama_swap_config() -> str:
    """Render a llama-swap YAML config for terra."""
    lines = [
        "healthCheckTimeout: 900",
        "logLevel: info",
        'logToStdout: "proxy"',
        "performance:",
        "  disabled: false",
        "  every: 15s",
        "startPort: 10001",
        "globalTTL: 0",
        "models:",
    ]

    for model in MODEL_CATALOG:
        cmd = model.get("cmd") or " ".join(
            shlex.quote(part) if part != "${PORT}" else part
            for part in [LLAMA_CPP_SERVER, *model["args"]]
        )
        capabilities = model.get("capabilities", {"in": ["text"], "out": ["text"]})
        lines.extend(
            [
                f'  "{model["id"]}":',
                f"    cmd: {json.dumps(cmd)}",
                f"    proxy: {json.dumps(model.get('proxy', 'http://127.0.0.1:${PORT}'))}",
                f"    aliases: {json.dumps(model.get('aliases', []))}",
                "    capabilities:",
                f"      in: {json.dumps(capabilities['in'])}",
                f"      out: {json.dumps(capabilities['out'])}",
                "      tools: true",
                f"      context: {model['context']}",
            ]
        )
        if "cmd_stop" in model:
            lines.append(f"    cmdStop: {json.dumps(model['cmd_stop'])}")
        if "check_endpoint" in model:
            lines.append(f"    checkEndpoint: {json.dumps(model['check_endpoint'])}")
        if "radiance" in model:
            # Radiance only answers to the model name in its YAML, so aliases are rewritten to it.
            lines.append(f"    useModelName: {json.dumps(model['id'])}")

    return "\n".join(lines) + "\n"


def radiance_models() -> list[dict[str, Any]]:
    """Return the catalog entries served by Radiance."""
    return [model for model in MODEL_CATALOG if "radiance" in model]


def strata_models() -> list[dict[str, Any]]:
    """Return the catalog entries served by Strata."""
    return [model for model in MODEL_CATALOG if "strata" in model]


def render_strata_config(model: dict[str, Any], port: int = 8081) -> dict[str, Any]:
    """Return the Strata server config for a catalog entry that has a "strata" key."""
    strata = model["strata"]
    geometry = strata["geometry"]
    tuning = f"{STRATA_TERMINAL_DIR}/tools/hip/gfx1201-hipblaslt-100202.txt"
    config: dict[str, Any] = {
        "exe": f"{STRATA_BUILDS[geometry]}/strata",
        "cwd": STRATA_TERMINAL_DIR,
        "lib_dirs": ["/opt/rocm/lib"],
        "port": port,
        "backend": "hip",
        "env": {"STRATA_HIPBLASLT_TUNING": tuning},
        "open_browser": False,
    }
    config.update(strata["server_config"])
    return config
