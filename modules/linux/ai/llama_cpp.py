"""Llama.cpp module for host configuration."""

import os

from pyinfra.operations import files, git, server

from modules.linux.ai.versions import VERSIONS
from modules.linux.module import HostModule


class LlamaCppModule(HostModule):
    """Manages llama.cpp installation and ROCm-optimized builds."""

    def __init__(self):
        """Initialize llama.cpp module paths."""
        self.git_dir = os.path.expanduser("~/git/llama.cpp")
        self.build_dir = os.path.join(self.git_dir, "build-pyinfra-hip")
        self.bin_dir = "/opt/llama-cpp"
        self.local_bin = os.path.expanduser("~/.local/bin")
        # Pin to a known-good upstream revision from the stack manifest.
        # 6d05498314db supports both Muse Glimmer and Qwen3.8's qwen35 architecture.
        self.version = VERSIONS["llama_cpp"]["commit"]
        # versions.toml switches the build on; off, the AI stack calls remove() instead of deploy().
        self.enabled = bool(VERSIONS["llama_cpp"].get("enabled", False))
        # The service only needs llama-server, not the embedded UI assets.
        self.build_ui = os.environ.get("LLAMA_CPP_BUILD_UI", "OFF")
        self.required_rocm_packages = "rocm-dev hipblas-dev rocblas-dev rocwmma-dev"
        self.user = os.environ.get("USER", "danny")

    def install(self):
        """Ensure ROCm dev packages and llama.cpp source are present."""
        # Install the ROCm build dependencies required by upstream HIP builds.
        server.shell(
            name="Install ROCm llama.cpp build dependencies (if missing)",
            commands=[
                f"if ! dpkg -s {self.required_rocm_packages} >/dev/null 2>&1; then "
                "apt-get update && "
                f"apt-get install -y {self.required_rocm_packages}; fi"
            ],
            _sudo=True,
        )

        # The install dir is user-owned so the build can update it without sudo.
        files.directory(
            name=f"Ensure {self.bin_dir} exists",
            path=self.bin_dir,
            present=True,
            user=self.user,
            group=self.user,
            _sudo=True,
        )
        files.directory(
            name=f"Ensure {self.local_bin} exists",
            path=self.local_bin,
            present=True,
        )

        git.repo(
            name="Clone llama.cpp source",
            src=VERSIONS["llama_cpp"]["repo"],
            dest=self.git_dir,
            pull=False,
        )

    def update(self):
        """Build/install the pinned release if it differs or is missing."""
        # We use a trick: only run the heavy build shell if version mismatch
        # This keeps the pyinfra plan clean and fast
        server.shell(
            name="Build and Install llama.cpp (This takes several minutes)",
            commands=[
                f"echo {self.version} > {self.git_dir}/LATEST_TAG",
                f"""
                set -eu

                LATEST=$(cat {self.git_dir}/LATEST_TAG)
                V_FILE="{self.bin_dir}/VERSION"
                BIN_FILE="{self.bin_dir}/llama-cli"
                BUILD_DIR="{self.build_dir}"
                STAGE_DIR="$BUILD_DIR/stage"

                cd "{self.git_dir}"
                if ! git diff --quiet || ! git diff --cached --quiet; then
                    echo "llama.cpp has local changes; refusing to deploy." >&2
                    exit 1
                fi
                if ! git cat-file -e "$LATEST^{{commit}}" 2>/dev/null; then
                    git fetch origin "$LATEST"
                fi
                git checkout --quiet --detach "$LATEST"
                # Accept the former abbreviated VERSION without rebuilding identical source.
                INSTALLED=""
                if [ -f "$V_FILE" ]; then
                    INSTALLED=$(git rev-parse "$(cat "$V_FILE")^{{commit}}" 2>/dev/null || true)
                fi

                # Check if current install has the HIP backend library.
                HAS_HIP=false
                if [ -f "$BIN_FILE" ] && \\
                    find "{self.bin_dir}" -maxdepth 1 -name 'libggml-hip.so*' | grep -q .; then
                    HAS_HIP=true
                fi

                if [ "$INSTALLED" != "$LATEST" ] || [ "$HAS_HIP" = false ]; then
                    echo "Starting build for version $LATEST..."
                    cd {self.git_dir}
                    mkdir -p "$BUILD_DIR"

                    export ROCM_PATH=/opt/rocm
                    export PATH=$ROCM_PATH/bin:$PATH
                    export LD_LIBRARY_PATH="$ROCM_PATH/lib:$ROCM_PATH/lib64"\\
"${{LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}}"
                    GPU_ARCH=$(rocminfo | grep -o 'gfx[0-9]\\+' | head -n 1)
                    if [ -z "$GPU_ARCH" ]; then
                        echo "Unable to detect AMD GPU architecture via rocminfo" >&2
                        exit 1
                    fi

                    # Enable rocWMMA Flash Attention kernels for RDNA4 HIP builds.
                    HIPCXX="$(hipconfig -l)/clang" HIP_PATH="$(hipconfig -R)" \
                    cmake -S . -B "$BUILD_DIR" \
                          -DGGML_HIP=ON \
                          -DGGML_HIP_ROCWMMA_FATTN=ON \
                          -DGPU_TARGETS="$GPU_ARCH" \
                          -DLLAMA_BUILD_UI={self.build_ui} \
                          -DLLAMA_BUILD_TESTS=OFF \
                          -DLLAMA_BUILD_EXAMPLES=OFF \
                          -DLLAMA_TESTS_INSTALL=OFF \
                          -DLLAMA_BUILD_TOOLS=ON \
                          -DLLAMA_BUILD_SERVER=ON \
                          -DCMAKE_BUILD_TYPE=Release \
                          -DCMAKE_INSTALL_PREFIX="$STAGE_DIR" \
                          -DCMAKE_INSTALL_BINDIR=. \
                          -DCMAKE_INSTALL_LIBDIR=. \
                          -DCMAKE_INSTALL_RPATH='$ORIGIN;/opt/rocm/lib;/opt/rocm/lib64'

                    cmake --build "$BUILD_DIR" --config Release -- -j$(nproc)
                    cmake --install "$BUILD_DIR" --prefix "$STAGE_DIR"

                    if [ -f "$STAGE_DIR/llama-cli" ] && \\
                        find "$STAGE_DIR" -maxdepth 1 -name 'libggml-hip.so*' | grep -q .; then
                        DEVICE_LIST=$("$STAGE_DIR/llama-cli" --list-devices)
                        printf '%s\n' "$DEVICE_LIST"
                        if ! printf '%s\n' "$DEVICE_LIST" | \\
                            awk 'NR > 1 && NF {{ found=1 }} END {{ exit found ? 0 : 1 }}'; then
                            echo "llama.cpp HIP build did not expose any usable devices" >&2
                            exit 1
                        fi
                        rsync -a --delete --exclude VERSION "$STAGE_DIR"/ {self.bin_dir}/
                        echo "$LATEST" > "$V_FILE"
                        rm -rf "$BUILD_DIR"
                        ln -sf {self.bin_dir}/llama-cli {self.local_bin}/llama-cli
                        ln -sf {self.bin_dir}/llama-server {self.local_bin}/llama-server
                    else
                        exit 1
                    fi
                else
                    echo "Already at latest version ($LATEST)."
                fi
                """,
            ],
        )

    def remove(self):
        """Remove the llama.cpp install and its symlinks; keep the ~/git/llama.cpp source."""
        files.directory(
            name="Remove /opt/llama-cpp",
            path=self.bin_dir,
            present=False,
            _sudo=True,
        )
        server.shell(
            name="Remove symlinks",
            commands=[
                f"rm -f {self.local_bin}/llama-cli",
                f"rm -f {self.local_bin}/llama-server",
            ],
        )
