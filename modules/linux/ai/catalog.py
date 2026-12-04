"""Shared local LLM catalog for terra."""

from __future__ import annotations

import json
import shlex
from typing import Any

from modules.linux.ai.versions import VERSIONS

MODEL_DIR = "/mnt/storage/llm-models"
LLAMA_CPP_SERVER = "/opt/llama-cpp/llama-server"
# Strata serves Qwen4-35B-A3B and Qwen3.8 Flash Next GSQ-RCO packs. modules/linux/ai/strata/
# clones it, builds one engine per geometry, fetches the shards listed under each entry's
# "strata" key, and writes each entry's server config.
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
# Flash Next cannot run on the q4_lite engine, nor Qwen4 on the flash_next one.
STRATA_BUILDS = {
    "flash_next": f"{STRATA_DIR}/build-hip",
    "q4_lite": f"{STRATA_DIR}/build-hip-q4lite",
}
QWEN4_DIR = f"{MODEL_DIR}/qwen4-strata"
QWEN4_GGUF_DIR = f"{MODEL_DIR}/UD-Q4_K_XL"
STRATA_ALLOWED_HOSTS = "terra,terra.nclabs.net,192.168.1.111"
STRATA_DATA_DIR = f"{MODEL_DIR}/Strata-data"
# EdeaBench (2026-12-04): Qwen4-35B-A3B UD-Q4_K_XL on Strata v0.2.26 won. Flash Next IQ2_XS
# (EdeaBench v0.1, 2026-10-17) stays in the catalog as the fallback.
DEFAULT_MODEL_ID = "qwen4-35b-a3b"
# EdeaBench 2026-12-03: Qwen4-35B-A3B matches the 27B and beats Qwen3.6 MoE, so both were dropped.
BENCHMARK_MODEL_IDS: list[str] = []


def strata_cmd(config_name: str) -> str:
    """Return the llama-swap command that serves one Strata config."""
    return (
        f"env -u LD_LIBRARY_PATH STRATA_ALLOWED_HOSTS={STRATA_ALLOWED_HOSTS} "
        f"sh -c 'cd {STRATA_DIR} && exec {STRATA_PYTHON} "
        f"terminal/serve/server.py --engine strata --config {config_name} --port ${{PORT}}'"
    )


MODEL_CATALOG: list[dict[str, Any]] = [
    {
        # Strata serves its own packs and needs the whole GPU; llama-swap stops other models first.
        # LD_LIBRARY_PATH is cleared so llama.cpp's libraries from the unit do not shadow Strata's.
        # Strata refuses unknown Host headers, and llama-swap passes the client's through.
        "id": "qwen4-35b-a3b",
        "files": [],
        "cmd": strata_cmd("strata-qwen4-35b-a3b.json"),
        "aliases": ["qwen4-35b-a3b-ud-q4_k_xl", "Qwen4-35B-A3B-UD-Q4_K_XL"],
        "context": 131072,
        "strata": {
            "geometry": "q4_lite",
            "config": f"{STRATA_DIR}/strata-qwen4-35b-a3b.json",
            # The model files stay where they are; the module never downloads or moves them.
            "shards": [],
            "required_paths": [
                f"{QWEN4_DIR}/pack-trunk40",
                f"{QWEN4_DIR}/qwen4-35b-a3b-q4kxl-trunk40.gguf",
                f"{QWEN4_DIR}/mtp-rt",
                f"{QWEN4_DIR}/expert-profile.bin",
                f"{QWEN4_GGUF_DIR}/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf",
            ],
            "server_config": {
                "args": [
                    "--pack",
                    f"{QWEN4_DIR}/pack-trunk40",
                    "--native",
                    f"{QWEN4_DIR}/qwen4-35b-a3b-q4kxl-trunk40.gguf",
                    "--native-dense-gguf",
                    f"{QWEN4_DIR}/qwen4-35b-a3b-q4kxl-trunk40.gguf",
                    "--ple-gguf",
                    f"{QWEN4_GGUF_DIR}/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf",
                    "--expert-profile",
                    f"{QWEN4_DIR}/expert-profile.bin",
                    "--expert-cache",
                    "auto",
                    "--prefill",
                    "4096",
                    "--vram-reserve-mib",
                    "512",
                    "--kv",
                    "int8",
                    "--spec",
                    "2",
                    "--max-context",
                    "131072",
                    "--kv-resident",
                    "32768",
                ],
                "tokenizer": f"{QWEN4_DIR}/pack-trunk40/tokenizer",
                "model_name": "qwen4-35b-a3b-ud-q4_k_xl",
                "arch": "qwen4exp_q4_lite",
                "log": f"{STRATA_DIR}/strata-qwen4-35b-a3b.log",
                "drafting": "off",
                "effort": "high",
                "thinking": "on",
                "qwen4_mtp": f"{QWEN4_DIR}/mtp-rt",
                "qwen4_mtp_mode": "on",
                "qwen4_mtp_spec": 3,
            },
        },
    },
    {
        # Fallback model. Same launch pattern as above; it needs the flash_next engine build.
        "id": "qwen3.8-flash-next-iq2_xs",
        "files": [],
        "cmd": strata_cmd("strata-iq2_xs.json"),
        "aliases": ["Qwen3.8-Flash-Next-GSQ-RCO-IQ2_XS"],
        "context": 131072,
        "strata": {
            "geometry": "flash_next",
            "config": f"{STRATA_DIR}/strata-iq2_xs.json",
            "model": "IQ2_XS",
            "repo_id": "ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF",
            "revision": "ed59f92082b1e93c0e96d60a8b11aab089b52f09",
            "shards": [
                {
                    "name": "Qwen3.8-Flash-Next-GSQ-RCO-IQ2_XS-00001-of-00002.gguf",
                    "size": 39225954592,
                    "sha256": "92cee27ae5bbadcd732416a0f7a7f0acc092399dbbe8f5a5efa707c2ec0a49d7",
                },
                {
                    # IQ3_XXS ships the same bytes as its 00002 shard under another name.
                    "name": "Qwen3.8-Flash-Next-GSQ-RCO-IQ2_XS-00002-of-00002.gguf",
                    "size": 28800138432,
                    "sha256": "316b46f3a2dbd68c900f43136ab9449f9dcc3725dfd8c794847c204bc161e113",
                },
            ],
            "required_paths": [
                f"{STRATA_DATA_DIR}/packs/iq2_xs",
                f"{STRATA_DATA_DIR}/mtp/rt",
            ],
            "server_config": {
                "args": [
                    "--pack",
                    f"{STRATA_DATA_DIR}/packs/iq2_xs",
                    "--native",
                    f"{STRATA_DATA_DIR}/models/IQ2_XS/"
                    "Qwen3.8-Flash-Next-GSQ-RCO-IQ2_XS-00001-of-00002.gguf",
                    "--ple-gguf",
                    f"{STRATA_DATA_DIR}/models/IQ2_XS/"
                    "Qwen3.8-Flash-Next-GSQ-RCO-IQ2_XS-00002-of-00002.gguf",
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
                "tokenizer": f"{STRATA_DATA_DIR}/packs/iq2_xs/tokenizer",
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
                '    proxy: "http://127.0.0.1:${PORT}"',
                f"    aliases: {json.dumps(model.get('aliases', []))}",
                "    capabilities:",
                f"      in: {json.dumps(capabilities['in'])}",
                f"      out: {json.dumps(capabilities['out'])}",
                "      tools: true",
                f"      context: {model['context']}",
            ]
        )

    return "\n".join(lines) + "\n"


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
