"""Radiance: the engine that serves terra's models from pinned Docker images.

Pulls each model's image by digest, puts each model's .rad container in place (downloaded at its
pinned revision, checked against its SHA-256 once and stamped), and writes each model's YAML config
under /etc/radiance. llama-swap starts and stops the container (see catalog.radiance_cmd); Rotom
knows it as the `radiance-qwen4` GPU tenant, whichever model it runs. Model data is never deleted
here.
"""

import io
import os
import shlex

from pyinfra.operations import files, server

from modules.linux.ai.catalog import (
    RADIANCE_CONFIG_DIR,
    RADIANCE_MODEL_DIR,
    radiance_models,
    render_radiance_config,
)
from modules.linux.module import HostModule


class RadianceModule(HostModule):
    """Pulls the Radiance images, fetches and verifies model containers, writes their configs."""

    def __init__(self):
        """Initialize the deploying user."""
        self.user = os.environ.get("USER", "danny")

    def install(self):
        """Pull each pinned image unless it is already present."""
        images = {m["radiance"]["image"]: m["radiance"]["release"] for m in radiance_models()}
        for image, release in images.items():
            quoted = shlex.quote(image)
            server.shell(
                name=f"Pull Radiance {release}",
                commands=[
                    f"docker image inspect {quoted} >/dev/null 2>&1 || docker pull -q {quoted}"
                ],
            )
        files.directory(
            name=f"Ensure {RADIANCE_CONFIG_DIR} exists",
            path=RADIANCE_CONFIG_DIR,
            mode="755",
            _sudo=True,
        )

    def update(self):
        """Put every model container in place and write its config."""
        for model in radiance_models():
            self._prepare_model(model)

    def _prepare_model(self, model):
        """Download the .rad at its pinned revision if missing, verify it once, write the YAML."""
        rad = model["radiance"]
        path = f"{RADIANCE_MODEL_DIR}/{rad['path']}"
        local_dir = os.path.dirname(path)
        filename = os.path.basename(path)
        stamp = f"{path}.sha256-ok"
        server.shell(
            name=f"Put the {model['id']} Radiance container in place and verify it",
            commands=[
                f"""
                set -eu
                export PATH="$HOME/.nix-profile/bin:$HOME/.local/bin:$PATH"
                mkdir -p "{local_dir}"
                want="{rad["sha256"]}"
                # The stamp holds the hash and the file's size and mtime, so later deploys skip
                # re-hashing 40 GB unless the file changed.
                id="$want $(stat -c '%s %Y' "{path}" 2>/dev/null || true)"
                if [ -f "{path}" ] && [ "$(cat "{stamp}" 2>/dev/null)" = "$id" ]; then
                    echo "{filename} is verified."
                    exit 0
                fi
                if [ ! -f "{path}" ]; then
                    hf download "{rad["repo_id"]}" "{filename}" --revision "{rad["revision"]}" \\
                        --local-dir "{local_dir}" </dev/null
                fi
                got="$(sha256sum "{path}" | cut -d' ' -f1)"
                if [ "$got" != "$want" ]; then
                    echo "{path}: sha256 $got, want $want" >&2
                    exit 1
                fi
                echo "$want $(stat -c '%s %Y' "{path}")" > "{stamp}"
                """
            ],
        )
        files.put(
            name=f"Write the {model['id']} Radiance config",
            src=io.StringIO(render_radiance_config(model)),
            dest=rad["config"],
            mode="644",
            _sudo=True,
        )

    def remove(self):
        """Leave the image and model data in place; removing them is a manual step."""
