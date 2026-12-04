"""Strata: the engine that serves Qwen4-35B-A3B and Qwen3.8 Flash Next on terra.

Rebuilds what llama-swap's Strata entries need: the pinned Strata checkout, one engine build
per geometry, the serve venv (terminal/.venv), every model's shards, and each model's server
config. It never deletes or re-downloads model data. Shards already on the storage disk are
moved or hard-linked into place, and missing ones are downloaded with resumable aria2 (see
fetch-shard.sh). Packs and MTP layers are not built here; they must already exist.
"""

import io
import json
import os

from pyinfra.operations import apt, files, server

from modules.linux.ai.catalog import (
    MODEL_DIR,
    STRATA_BUILDS,
    STRATA_COMMIT,
    STRATA_DATA_DIR,
    STRATA_DIR,
    STRATA_PYTHON,
    STRATA_REPO,
    STRATA_TAG,
    STRATA_TERMINAL_DIR,
    render_strata_config,
    strata_models,
)
from modules.linux.module import HostModule

_FETCH_SCRIPT = os.path.join(os.path.dirname(__file__), "fetch-shard.sh")


# Everything but the geometry is the same for every build: HIP on terra's R9700 (gfx1201).
_CMAKE_FLAGS = (
    "-DCMAKE_BUILD_TYPE=Release -DSTRATA_ENABLE_HIP=ON -DSTRATA_ENABLE_CUDA=OFF "
    "-DSTRATA_BUILD_TESTS=OFF -DSTRATA_NATIVE_EXPERTS=ON -DCMAKE_HIP_ARCHITECTURES=gfx1201 "
    "-DCMAKE_HIP_COMPILER=/opt/rocm/llvm/bin/clang++ -DCMAKE_PREFIX_PATH=/opt/rocm"
)


class StrataModule(HostModule):
    """Clones Strata, builds its engines and venv, and writes each model's server config."""

    def __init__(self, port=8081):
        """Initialize Strata paths.

        Args:
            port: Port written into each config; llama-swap passes its own port instead.
        """
        self.user = os.environ.get("USER", "danny")
        self.port = port
        self.fetch_script = f"/home/{self.user}/.local/libexec/strata-fetch-shard"

    def install(self):
        """Install prerequisites and put Strata at the pinned release.

        A missing checkout is a shallow clone of the tag. A clean checkout on another commit is
        moved to the tag (update then rebuilds the engines); one with local changes stops
        the deploy.
        """
        apt.packages(
            name="Install Strata prerequisites",
            packages=["git", "aria2", "cmake", "ninja-build", "python3-venv", "python3-pip"],
            _sudo=True,
        )
        server.shell(
            name=f"Fetch Strata {STRATA_TAG}",
            commands=[
                f"""
                set -eu
                if [ ! -d "{STRATA_DIR}/.git" ]; then
                    git clone --quiet --depth 1 --branch "{STRATA_TAG}" \\
                        "{STRATA_REPO}" "{STRATA_DIR}"
                fi
                cd "{STRATA_DIR}"
                if [ "$(git rev-parse HEAD)" != "{STRATA_COMMIT}" ]; then
                    if ! git diff --quiet || ! git diff --cached --quiet; then
                        echo "Strata has local changes; not moving it to {STRATA_TAG}." >&2
                        exit 1
                    fi
                    depth=""
                    [ -f .git/shallow ] && depth="--depth 1"
                    git fetch --quiet $depth origin "refs/tags/{STRATA_TAG}:refs/tags/{STRATA_TAG}"
                    git checkout --quiet "{STRATA_COMMIT}"
                fi
                """
            ],
        )

    def update(self):
        """Build the venv and engines, put every shard in place, and write each model's config."""
        files.put(
            name="Install the Strata shard fetcher",
            src=_FETCH_SCRIPT,
            dest=self.fetch_script,
            mode="755",
        )
        self._prepare_venv()
        for geometry in sorted({m["strata"]["geometry"] for m in strata_models()}):
            self._build_engine(geometry)
        for model in strata_models():
            self._prepare_model(model)

    def _prepare_venv(self):
        """Create terminal/.venv (Python 3.12, uv) from terminal/requirements.txt."""
        venv = f"{STRATA_TERMINAL_DIR}/.venv"
        req = f"{STRATA_TERMINAL_DIR}/requirements.txt"
        stamp = f"{venv}/.dotfiles-requirements"
        server.shell(
            name="Prepare the Strata serve venv",
            commands=[
                f"""
                set -eu
                export PATH="$HOME/.nix-profile/bin:$HOME/.local/bin:$PATH"
                command -v uv >/dev/null || {{ echo "uv is required." >&2; exit 1; }}
                want="$(sha256sum "{req}" | cut -d' ' -f1)"
                if [ -x "{STRATA_PYTHON}" ] && [ "$(cat "{stamp}" 2>/dev/null)" = "$want" ] \
                    && "{STRATA_PYTHON}" -c 'import numpy, jinja2, yaml, requests, tqdm, regex' \
                        2>/dev/null; then
                    echo "Strata venv is current."
                    exit 0
                fi
                [ -x "{STRATA_PYTHON}" ] || uv venv --python 3.12 "{venv}"
                uv pip install --python "{STRATA_PYTHON}" -r "{req}"
                echo "$want" > "{stamp}"
                """
            ],
        )

    def _build_engine(self, geometry):
        """Build the engine for one geometry unless its build already matches the pin."""
        build = STRATA_BUILDS[geometry]
        stamp = f"{build}/.dotfiles-build"
        want = f"{STRATA_COMMIT} {geometry} {_CMAKE_FLAGS}"
        server.shell(
            name=f"Build the Strata {geometry} engine",
            commands=[
                f"""
                set -eu
                cd "{STRATA_DIR}"
                want='{want}'
                if [ -x "{build}/strata" ] && [ "$(cat "{stamp}" 2>/dev/null)" = "$want" ]; then
                    echo "Strata {geometry} engine is current."
                    exit 0
                fi
                # A running engine would block replacing its binary.
                systemctl stop llama-swap.service 2>/dev/null || true
                pkill -x strata 2>/dev/null || true
                cmake -G Ninja -S engine -B "{build}" {_CMAKE_FLAGS} \
                    -DSTRATA_GEOMETRY={geometry} \
                    >> "{STRATA_DIR}/strata-build-{geometry}.log" 2>&1 \
                    || {{ tail -20 "{STRATA_DIR}/strata-build-{geometry}.log"; exit 1; }}
                cmake --build "{build}" --target strata \
                    >> "{STRATA_DIR}/strata-build-{geometry}.log" 2>&1 \
                    || {{ tail -20 "{STRATA_DIR}/strata-build-{geometry}.log"; exit 1; }}
                echo "$want" > "{stamp}"
                """
            ],
        )

    def _prepare_model(self, model):
        """Put one model's shards in place, check its files, and write its server config."""
        strata = model["strata"]
        if strata["shards"]:
            name = strata["model"]
            dest_dir = f"{STRATA_DATA_DIR}/models/{name}"
            base = f"https://huggingface.co/{strata['repo_id']}/resolve/{strata['revision']}/{name}"
            server.shell(
                name=f"Put Strata {name} shards in place (move or resume, never re-download)",
                commands=[
                    f'"{self.fetch_script}" "{dest_dir}" "{shard["name"]}" {shard["size"]} '
                    f'{shard["sha256"]} "{base}/{shard["name"]}" '
                    f'"{STRATA_DATA_DIR}/models" "{MODEL_DIR}"'
                    for shard in strata["shards"]
                ],
            )
        checks = [
            f'test -e "{path}" || {{ echo "{model["id"]}: missing {path}" >&2; exit 1; }}'
            for path in strata["required_paths"]
        ]
        server.shell(name=f"Check the {model['id']} model files", commands=checks)
        config = json.dumps(render_strata_config(model, self.port), indent=1) + "\n"
        files.put(
            name=f"Write the {model['id']} Strata config",
            src=io.StringIO(config),
            dest=strata["config"],
            mode="644",
        )

    def remove(self):
        """Leave Strata and its model data in place; removing them is a manual step."""
