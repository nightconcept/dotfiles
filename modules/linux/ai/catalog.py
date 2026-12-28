"""Shared local LLM catalog for terra."""

from __future__ import annotations

import grp
import json
import shlex
from typing import Any

from modules.linux.ai.versions import VERSIONS

MODEL_DIR = "/mnt/storage/llm-models"
LLAMA_CPP_SERVER = "/opt/llama-cpp/llama-server"
# Off in versions.toml (see STRATA_ENABLED). When on, modules/linux/ai/strata/ installs its ROCm
# toolkit, clones it, builds each engine, fetches each "strata" entry's files and writes its config.
STRATA_ENABLED = bool(VERSIONS["strata"].get("enabled", False))
STRATA_REPO = VERSIONS["strata"]["repo"]
# Built from source for terra's R9700 (gfx1201). Rerun comparisons after changing this pin.
STRATA_TAG = VERSIONS["strata"]["release"]
STRATA_COMMIT = VERSIONS["strata"]["commit"]
STRATA_DIR = "/home/danny/git/Strata"
# v0.2.x keeps the server and its Python environment under terminal/.
STRATA_TERMINAL_DIR = f"{STRATA_DIR}/terminal"
STRATA_PYTHON = f"{STRATA_TERMINAL_DIR}/.venv/bin/python"
STRATA_ROCM = VERSIONS["strata"]["rocm"]
STRATA_ROCM_DIR = f"/opt/therock-{STRATA_ROCM['release']}"
# Each engine is its own program, built from its own source tree into its own build directory.
STRATA_ENGINES = {
    "nemochonk": {
        "source": "engine/src/nemochonk/hip",
        "build": f"{STRATA_DIR}/build-hip-nemochonk",
        "target": "ncx",
        "binary": "strata-nemochonk",
    },
}
STRATA_ALLOWED_HOSTS = "terra,terra.nclabs.net,192.168.1.111"
NEMOCHONK = VERSIONS["strata"]["nemochonk"]
NEMOCHONK_ID = "nemochonk-gsq-rco-iq3_s"
NEMOCHONK_DIR = f"{MODEL_DIR}/nemochonk"
# The context EdeaBench ran (docs/ai.md, Nemochonk); longer is untested on 32 GB.
NEMOCHONK_CONTEXT = 131072

# Radiance serves models from its Docker images (modules/linux/ai/radiance.py). An image brings its
# own ROCm userland; the host gives /dev/kfd and /dev/dri. memlock is unlimited in the container
# because Radiance pins tables and offloaded weights in host RAM.
RADIANCE = VERSIONS["radiance"]
RADIANCE_MODEL_DIR = f"{MODEL_DIR}/radiance"
RADIANCE_CONFIG_DIR = "/etc/radiance"
# One name for every Radiance model (llama-swap runs one at a time). It is the GPU tenant Rotom
# knows, so renaming it needs Rotom's config changed too.
RADIANCE_CONTAINER = "radiance-qwen4"
# Radiance reads its port from its YAML only, so llama-swap proxies to this fixed port.
RADIANCE_PORT = 8060

NEMOCHONK_RADIANCE_ID = "nemochonk-nano-iq2r-xl"

# NemoChonk on Radiance since 2026-12-28: it beats the Strata build on EdeaBench (docs/ai.md).
DEFAULT_MODEL_ID = NEMOCHONK_RADIANCE_ID
DEFAULT_CONTEXT = NEMOCHONK_CONTEXT
# Qwen4 is kept for switching back, and so is the Strata build, which is off (docs/ai.md).
QWEN4_ID = "qwen4-35b-a3b"
QWEN4_CONTEXT = 262144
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


def radiance_cmd(config_name: str, image: str) -> str:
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
        image,
        "--config",
        f"/configs/{config_name}",
    ]
    return f"sh -c 'docker rm -f {RADIANCE_CONTAINER} >/dev/null 2>&1; exec {shlex.join(run)}'"


def render_radiance_config(model: dict[str, Any]) -> str:
    """Return the Radiance YAML for a catalog entry that has a "radiance" key."""
    rad = model["radiance"]
    memory = f"gpu-headroom-mib: {rad['gpu_headroom_mib']}"
    if "host_headroom_mib" in rad:
        memory += f", host-headroom-mib: {rad['host_headroom_mib']}"
    lines = [
        "# Managed by dotfiles (modules/linux/ai/catalog.py).",
        "# Tuning and benchmarks: dotfiles docs/ai.md, Radiance tuning.",
        f"server: {{host: 127.0.0.1, port: {RADIANCE_PORT}}}",
        f"memory: {{{memory}}}",
        "models:",
        f"  {model['id']}:",
        f"    model: /models/{rad['path']}",
    ]
    lines += [f"    {key}: {value}" for key, value in rad["settings"].items()]
    return "\n".join(lines) + "\n"


def _hf_file(source: dict[str, Any], name: str, size: int, sha256: str) -> dict[str, Any]:
    """Return one file of a pinned Hugging Face revision, as the Strata fetcher takes it."""
    url = f"https://huggingface.co/{source['repo_id']}/resolve/{source['revision']}"
    path = name if source is NEMOCHONK else f"tokenizer/{name}"
    return {"name": name, "size": size, "sha256": sha256, "url": f"{url}/{path}"}


def _radiance_entry(
    model_id: str, pin: dict[str, Any], directory: str, context: int, aliases: list[str], **rad: Any
) -> dict[str, Any]:
    """Return the catalog entry for one pinned Radiance model and its YAML settings."""
    config = f"{model_id}.yaml"
    return {
        "id": model_id,
        "files": [],
        "cmd": radiance_cmd(config, pin.get("image", RADIANCE["image"])),
        "cmd_stop": f"docker stop -t 30 {RADIANCE_CONTAINER}",
        "proxy": f"http://127.0.0.1:{RADIANCE_PORT}",
        "check_endpoint": "/v1/models",
        "aliases": aliases,
        "context": context,
        "radiance": {
            "image": pin.get("image", RADIANCE["image"]),
            "release": pin.get("release", RADIANCE["release"]),
            "repo_id": pin["repo_id"],
            "revision": pin["revision"],
            "sha256": pin["sha256"],
            "path": f"{directory}/{pin['filename']}",
            "config": f"{RADIANCE_CONFIG_DIR}/{config}",
            **rad,
        },
    }


# Served only when STRATA_ENABLED.
STRATA_CATALOG: list[dict[str, Any]] = [
    {
        # Needs 31.5 GB of VRAM and pins ~33 GB of host RAM; llama-swap runs one model at a time.
        "id": NEMOCHONK_ID,
        "files": [],
        "cmd": strata_cmd("nemochonk-iq3_s.json"),
        "aliases": [],
        "context": NEMOCHONK_CONTEXT,
        "strata": {
            "engine": "nemochonk",
            "config": f"{STRATA_DIR}/nemochonk-iq3_s.json",
            "files": {
                NEMOCHONK_DIR: [
                    _hf_file(NEMOCHONK, *(NEMOCHONK[k] for k in ("filename", "size", "sha256")))
                ],
                f"{NEMOCHONK_DIR}/tokenizer": [
                    _hf_file(NEMOCHONK["tokenizer"], name, size, sha256)
                    for name, (size, sha256) in NEMOCHONK["tokenizer"]["files"].items()
                ],
            },
            "server_config": {
                "args": [
                    "--model",
                    f"{NEMOCHONK_DIR}/{NEMOCHONK['filename']}",
                    "--ctx",
                    str(NEMOCHONK_CONTEXT),
                ],
                "tokenizer": f"{NEMOCHONK_DIR}/tokenizer",
                "model_name": NEMOCHONK_ID,
                "log": f"{STRATA_DIR}/nemochonk-iq3_s.log",
            },
        },
    },
]

MODEL_CATALOG: list[dict[str, Any]] = [
    # The default. It takes the whole GPU; 1.4 GiB of experts that do not fit sit in host RAM.
    _radiance_entry(
        NEMOCHONK_RADIANCE_ID,
        RADIANCE["nemochonk"],
        "nemochonk-iq2r-xl",
        NEMOCHONK_CONTEXT,
        ["nemochonk"],
        gpu_headroom_mib=96,
        host_headroom_mib=4096,
        # The publisher's single-card config (examples/nemochonk-nano-tp1-iq2r-xl-mtp.yaml), as
        # benchmarked, with max-model-len lowered to 131072.
        settings={
            "tp": 1,
            "placement": "expert_tiered",
            "host-pool-mib": 2048,
            "kv-cache-dtype": "fp8",
            "state-cache-dtype": "f32",
            "embedding-placement": "ram",
            "vision-tower-placement": "ram",
            "num-speculative-tokens": 3,
            "draft-window": "fixed",
            "draft-coupling": "on",
            "draft-verify": "traversal",
            "draft-depth": "adaptive",
            "draft-depth-max": 3,
            "draft-depth-min": 1,
            "draft-depth-stop": 0.45,
            "draft-depth-load": "on",
            "draft-suffix": "on",
            "draft-suffix-max": 5,
            "draft-hybrid": "off",
            "max-model-len": NEMOCHONK_CONTEXT,
            "max-num-seqs": 2,
            "max-num-batched-tokens": 2048,
            "prefix-resume": "nearest",
            "checkpoint-dtype": "bf16",
            "checkpoint-slots": 32,
            "temp": 1.0,
            "top-p": 1.0,
            "min-p": 0.005,
            "reasoning-effort": "high",
        },
    ),
    *(STRATA_CATALOG if STRATA_ENABLED else []),
    # Qwen4 needs 29 GB of VRAM and ~25 GB of pinned host RAM.
    _radiance_entry(
        QWEN4_ID,
        RADIANCE["qwen4"],
        "iq4r-v4-df2",
        QWEN4_CONTEXT,
        ["qwen4-35b-a3b-iq4r-df2"],
        gpu_headroom_mib=768,
        # Bench sweep (docs/ai.md): adaptive DFlash2 beat fixed depths and MTP; 8 seqs lifts the
        # 8-stream aggregate from 425 to 588 t/s; 262K context backs 3.5 full sessions.
        settings={
            "tp": 1,
            "kv-cache-dtype": "i8",
            "max-num-seqs": 8,
            "max-model-len": QWEN4_CONTEXT,
            "prefix-cache-mib": 2048,
            "checkpoint-slots": 32,
            "draft-window": "adaptive",
            # Qwen4 ends ~1 in 3 long thinking turns with no answer (docs/ai.md, Thinking
            # budget); forcing </think> at 12K tokens stopped it in 18 of 18 replays.
            "thinking-token-budget": 12288,
        },
    ),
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
    engine = STRATA_ENGINES[strata["engine"]]
    config: dict[str, Any] = {
        "exe": f"{engine['build']}/{engine['binary']}",
        "cwd": STRATA_TERMINAL_DIR,
        "lib_dirs": [f"{STRATA_ROCM_DIR}/lib"],
        "port": port,
        "backend": "hip",
        "open_browser": False,
    }
    config.update(strata["server_config"])
    return config
