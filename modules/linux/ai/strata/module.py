"""Strata: the engine that serves Nemochonk on terra.

Rebuilds what llama-swap's Strata entry needs: the pinned ROCm toolkit, the pinned Strata
checkout, the engine build, the serve venv (terminal/.venv), the model's files, and its
server config. It never deletes or re-downloads model data. Files already on the storage
disk are moved or hard-linked into place, and missing ones are downloaded with resumable
aria2 (see fetch-shard.sh).
"""

import io
import json
import os

from pyinfra.operations import apt, files, server

from modules.linux.ai.catalog import (
    MODEL_DIR,
    STRATA_COMMIT,
    STRATA_DIR,
    STRATA_ENGINES,
    STRATA_PYTHON,
    STRATA_REPO,
    STRATA_ROCM,
    STRATA_ROCM_DIR,
    STRATA_TAG,
    STRATA_TERMINAL_DIR,
    render_strata_config,
    strata_models,
)
from modules.linux.module import HostModule

_FETCH_SCRIPT = os.path.join(os.path.dirname(__file__), "fetch-shard.sh")


# Downloaded toolkit archives are kept, so a reinstall needs no 2 GB download.
_TOOLCHAIN_DIR = f"{MODEL_DIR}/toolchains"

# HIP on terra's R9700 (gfx1201), with every compiler and library taken from the pinned toolkit.
_CLANG = f"{STRATA_ROCM_DIR}/llvm/bin/clang"
_HIP_FLAGS = (
    f"--rocm-path={STRATA_ROCM_DIR} "
    f"--rocm-device-lib-path={STRATA_ROCM_DIR}/lib/llvm/amdgcn/bitcode"
)
_CMAKE_FLAGS = (
    "-DCMAKE_BUILD_TYPE=Release -DNC_HIP_ARCH=gfx1201 "
    f"-DCMAKE_C_COMPILER={_CLANG} -DCMAKE_CXX_COMPILER={_CLANG}++ "
    f"-DCMAKE_HIP_COMPILER={_CLANG}++ -DCMAKE_HIP_COMPILER_ROCM_ROOT={STRATA_ROCM_DIR} "
    f'"-DCMAKE_PREFIX_PATH={STRATA_ROCM_DIR};{STRATA_ROCM_DIR}/lib/rocm_sysdeps" '
    f'"-DCMAKE_HIP_FLAGS={_HIP_FLAGS}"'
)


class StrataModule(HostModule):
    """Installs Strata's toolkit, builds its engines and venv, and writes model configs."""

    def __init__(self, port=8081):
        """Initialize Strata paths.

        Args:
            port: Port written into each config; llama-swap passes its own port instead.
        """
        self.user = os.environ.get("USER", "danny")
        self.port = port
        self.fetch_script = f"/home/{self.user}/.local/libexec/strata-fetch-shard"

    def install(self):
        """Install prerequisites and the ROCm toolkit, and put Strata at the pinned release.

        A missing checkout is a shallow clone of the tag. A clean checkout on another commit is
        moved to the tag (update then rebuilds the engines); one with local changes stops
        the deploy.
        """
        apt.packages(
            name="Install Strata prerequisites",
            packages=["git", "aria2", "cmake", "ninja-build", "python3-venv", "python3-pip"],
            _sudo=True,
        )
        self._prepare_rocm()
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
        for engine in sorted({m["strata"]["engine"] for m in strata_models()}):
            self._build_engine(engine)
        for model in strata_models():
            self._prepare_model(model)

    def _prepare_rocm(self):
        """Download the pinned toolkit, check its hash, and unpack it under /opt."""
        release = STRATA_ROCM["release"]
        sha = STRATA_ROCM["sha256"]
        archive = f"{_TOOLCHAIN_DIR}/{os.path.basename(STRATA_ROCM['url'])}"
        stamp = f"{STRATA_ROCM_DIR}/.dotfiles-sha256"
        server.shell(
            name=f"Download the ROCm {release} toolkit",
            commands=[
                f"""
                set -eu
                [ "$(cat "{stamp}" 2>/dev/null)" = "{sha}" ] && exit 0
                mkdir -p "{_TOOLCHAIN_DIR}"
                if [ ! -f "{archive}" ]; then
                    aria2c --continue=true --max-connection-per-server=8 --split=8 \\
                        --console-log-level=warn --summary-interval=0 \\
                        --dir="{_TOOLCHAIN_DIR}" --out="{os.path.basename(archive)}.part" \\
                        "{STRATA_ROCM["url"]}"
                    mv -n "{archive}.part" "{archive}"
                fi
                echo "{sha}  {archive}" | sha256sum --check --status \\
                    || {{ echo "{archive}: sha256 differs from the pin" >&2; exit 1; }}
                """
            ],
        )
        server.shell(
            name=f"Unpack the ROCm {release} toolkit into {STRATA_ROCM_DIR}",
            commands=[
                f"""
                set -eu
                [ "$(cat "{stamp}" 2>/dev/null)" = "{sha}" ] && exit 0
                rm -rf "{STRATA_ROCM_DIR}.partial"
                mkdir -p "{STRATA_ROCM_DIR}.partial"
                tar -xzf "{archive}" --no-same-owner -C "{STRATA_ROCM_DIR}.partial"
                echo "{sha}" > "{STRATA_ROCM_DIR}.partial/.dotfiles-sha256"
                rm -rf "{STRATA_ROCM_DIR}"
                mv "{STRATA_ROCM_DIR}.partial" "{STRATA_ROCM_DIR}"
                """
            ],
            _sudo=True,
        )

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

    def _build_engine(self, name):
        """Build one engine unless its build already matches the pins."""
        engine = STRATA_ENGINES[name]
        build = engine["build"]
        binary = f"{build}/{engine['binary']}"
        stamp = f"{build}/.dotfiles-build"
        log = f"{STRATA_DIR}/strata-build-{name}.log"
        want = f"{STRATA_COMMIT} {STRATA_ROCM['sha256']} {engine['source']} {_CMAKE_FLAGS}"
        server.shell(
            name=f"Build the Strata {name} engine",
            commands=[
                f"""
                set -eu
                cd "{STRATA_DIR}"
                want='{want.replace(chr(34), "")}'
                if [ -x "{binary}" ] && [ "$(cat "{stamp}" 2>/dev/null)" = "$want" ]; then
                    echo "Strata {name} engine is current."
                    exit 0
                fi
                # A running engine would block replacing its binary.
                systemctl stop llama-swap.service 2>/dev/null || true
                cmake -G Ninja -S {engine["source"]} -B "{build}" {_CMAKE_FLAGS} \\
                    >> "{log}" 2>&1 || {{ tail -20 "{log}"; exit 1; }}
                cmake --build "{build}" --target {engine["target"]} -j 8 \\
                    >> "{log}" 2>&1 || {{ tail -20 "{log}"; exit 1; }}
                echo "$want" > "{stamp}"
                """
            ],
        )

    def _prepare_model(self, model):
        """Put one model's files in place and write its server config."""
        strata = model["strata"]
        for dest_dir, entries in strata["files"].items():
            server.shell(
                name=f"Put {model['id']} files in {dest_dir} (move or resume, never re-download)",
                commands=[
                    f'"{self.fetch_script}" "{dest_dir}" "{entry["name"]}" {entry["size"]} '
                    f'{entry["sha256"]} "{entry["url"]}" "{MODEL_DIR}"'
                    for entry in entries
                ],
            )
        config = json.dumps(render_strata_config(model, self.port), indent=1) + "\n"
        files.put(
            name=f"Write the {model['id']} Strata config",
            src=io.StringIO(config),
            dest=strata["config"],
            mode="644",
        )

    def remove(self):
        """Leave Strata and its model data in place; removing them is a manual step."""
