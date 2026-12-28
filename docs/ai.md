# Terra AI stack

`modules/linux/ai/module.py` exposes `AIStackModule.deploy()` to Terra's host config.
The module owns the model catalog, Radiance, Strata, llama.cpp, llama-swap, Hermes, and Hermes alerts.
Hugging Face CLI and Colab remain independent tooling in the host config.

The deployment order is:

1. Prepare model storage and catalog files.
2. Pull the pinned Radiance image, verify its model container, and write `/etc/radiance/*.yaml`.
3. Prepare Strata, its engine build, and its model packs, only when it is enabled (it is off).
4. Prepare llama.cpp when it is enabled; otherwise remove `/opt/llama-cpp`.
5. Configure and restart llama-swap, unless Rotom's GPU lease window is open.
6. Prepare the pinned Hermes runtime and update its model config.
7. Restart Hermes and enable its alert timer.

Rotom remains the authority for GPU lease windows.
The router does not start during an open window.
Hermes skips the router model-list check during that window.

## Software and model pins

`modules/linux/ai/versions.toml` records software pins for Radiance, llama.cpp, llama-swap, Strata (with its
ROCm toolkit and Nemochonk's files), and Hermes.
The Radiance pin is a Docker image digest plus the model container's repository revision and SHA-256.
Git source pins use full commit hashes.
The Strata release label describes its commit and selects the initial shallow clone.
The llama-swap binary downloads use architecture-specific SHA-256 hashes.
The Hermes pin selects the release; its PM lock selects Python and tools.
Environment variables no longer override llama.cpp or llama-swap source versions.

`modules/linux/ai/catalog.py` records model IDs, files, serving arguments, and the default model.
llama-swap serves one of these at a time:

- `nemochonk-nano-iq2r-xl` (default, Hermes and pi use it; alias `nemochonk`): NemoChonk Nano 95B-A7B
  IQ2R-XL + MTP on Radiance, 131K context, high effort. See [Nemochonk](#nemochonk).
- `qwen4-35b-a3b`: Qwen4-35B-A3B IQ4R-V4 + DFlash2 on Radiance, 262K context. The default until
  2026-12-27.

To change the default, set `DEFAULT_MODEL_ID` and `DEFAULT_CONTEXT` in the catalog and
  `localModelId` in `modules/home/programs/pi.nix`. See [Radiance tuning](#radiance-tuning).

### Archived models

Moved to `/mnt/lancelot/ai/models/` on 2026-12-27 because nothing used them. Each old path under
`/mnt/storage/llm-models/` is a symlink to the archive.

- Qwen3.8 Flash Next (`qfn`), in `qfn/`: the IQ2_XS and IQ3_XXS GGUF files, pack, MTP and DFlash2 layers.
  To serve it again, move the files back and restore its catalog entry and Strata build from git history.
- ComfyUI checkpoints, in `comfyui-checkpoints/`: ComfyUI still finds them, but loads from the HDD array.

## Radiance

Radiance runs in Docker (`stilldeadcode/radiance`, pinned by digest), so the host ROCm stays untouched: the
image brings its own ROCm userland and gets `/dev/kfd` and `/dev/dri`. llama-swap starts the container
`radiance-qwen4` on demand, proxies to its fixed port 8060 (Radiance reads its port from its YAML only),
rewrites aliases to the YAML's model name (`useModelName`), and stops it with `docker stop`. The unit's
`ExecStopPost` removes the container too, so it never holds the card after llama-swap stops.

Every model runs the one image pinned under `[radiance]` in `versions.toml` (2.12.0 since 2026-12-28), and
the one container name, which is the tenant Rotom knows. The Qwen4 tuning and thinking-budget numbers below
were measured on 2.7.0 and 2.9.0.

Qwen4 needs 29 GB of VRAM and ~25 GB of host RAM, most of it pinned (the 19 GiB PLE n-gram table and the token
embedding), so the container runs with `--ulimit memlock=-1:-1`; the host's limit is unchanged. The
container is outside llama-swap's cgroup, so Rotom lists it as the `radiance-qwen4` GPU tenant
(`evict = true`, in `~/.config/rotom/config.toml` and Vesper's `fleet/rotom.toml`). A GPU lease that
starts it itself must `rotom gpu attach <lease> docker:radiance-qwen4` first, or Rotom stops it.

The model file lives in `/mnt/storage/llm-models/radiance/`. The deploy downloads it at its pinned
revision when missing and checks its SHA-256 once; a `.sha256-ok` stamp skips the 40 GB hash afterwards.

### Radiance tuning

Measured 2026-12-09 on terra (one R9700 at PCIe Gen4 x8, Resizable BAR off) with davetha's
`Qwen4-35B-A3B-Radiance-IQ4R-V4-DFlash2` container on Radiance 2.7.0. The bench lab was temporary;
its archive is `/mnt/lancelot/ai/archive/radiance-lab-2026-12-09.tar.zst` (configs, scripts, raw JSON).

Single-stream decode, mean t/s over code, JSON, prose, math and edit tasks (1,024-token replies, Qwen4's
own sampler); runs within ~10% are ties:

| Drafter | mean | prose | aggregate at 1 / 2 / 4 / 8 streams |
|---|---:|---:|---|
| none | 121 | 121 | 120 / 203 / 309 / 285 |
| MTP depth 2 (plain IQ4R-V4 container) | 185 | 158 | 173 / 282 / 404 / 423 |
| DFlash2 fixed 3 | 212 | 161 | 202 / 338 / 465 / 431 |
| **DFlash2 adaptive (live)** | **244** | 156 | 215 / 368 / 424 / 425; **588** at 8 seqs |

Why the live settings (`catalog.py`):

- `draft-window: adaptive`: beat fixed DFlash2 depths and MTP. DFlash2 gains most on JSON, math and
  code, least on prose; the Hermes loop decodes at ~177 t/s because tool turns are short and prose-heavy.
- `max-num-seqs: 8`: lifts the 8-stream aggregate from 425 to 588 t/s with no single-stream loss.
- `max-model-len: 262144`: prefill holds 8,100-8,900 t/s up to 233K tokens; a needle was found at every
  depth of a 187K prompt; the KV pool backs 3.5 full-length sessions.
- `kv-cache-dtype: i8` (bf16 gave no speed); `gpu-headroom-mib: 768` (256 gave nothing);
  `checkpoint-slots: 32` (repeated long prefixes resume instead of refilling; 2 GiB pinned).
- `thinking-token-budget: 12288`: see [Thinking budget](#thinking-budget).
- MTP-only comparison container: `reference/iq4r-v4-mtp/` in the archive; MTP depth 2 beats 3 and 4.

Quality (EdeaBench, k=3, judged by claude-opus-5-5.r1, scoring s2): composite 85.4, against 85.1 for the
same model on Strata Q4 (90 t/s) and 84.6 for Qwen3.8 Flash Next IQ2_XS on Strata (98 t/s): a tie within
the sample spread; the win is speed. Tool calls: 22-23 of 24, every call valid JSON.

terra decodes ~10-15% under the same container's published numbers (prefill matches): the PLE n-gram
table is read from host RAM over the link every token, and kernel arguments cross it at every launch.
Enabling Above 4G Decoding + Re-Size BAR in firmware and finding why the slot trains at x8 would help.
Radiance's startup report also flags the CPU governor (`performance`) and swappiness (`10`): during the
bench, one ~20 s GPU stall cleared after the swap was flushed into RAM. These were set by hand and do not
survive a reboot.

Thinking: Qwen4's template takes `reasoning_effort` `off`, `low`, `high` (default) and `xhigh`; there is
no `medium`.

### Thinking budget

Qwen4 sometimes ends a long thinking turn with end-of-turn instead of `</think>`, mid-plan, so the
reply has no answer and no tool call (EdeaBench v2.5 FI8/FI9 lost whole tasks to it). Replays on
2026-12-12 of two such turns, 6 tries each: Radiance 2.7.0 with DFlash2 2 of 6 empty, 2.9.0 with
DFlash2 4 of 6, 2.9.0 and 2.7.0 without a drafter 2 of 6 each. So it is the model, not the engine
version or the drafter; upstream 2.8.0/2.9.0 have no fix. With `thinking-token-budget` (the server
forces `</think>` at the budget) no reply was empty: 8K 0 of 6, 12K 0 of 6 on 2.7.0 and 0 of 6 on
2.9.0; every turn went on to a tool call. 12K keeps more room to plan. A request's own
`thinking_token_budget` overrides it.

## Strata (off)

Strata is off since 2026-12-28: `enabled = false` under `[strata]` in `versions.toml`. The deploy builds no
engine and llama-swap serves no Strata model. The checkout, toolkit and GGUF files stay on disk. To use it
again, set `enabled = true`, deploy, and add `nemochonk-gsq-rco-iq3_s` back to `otherLocalModelIds` in
`modules/home/programs/pi.nix`. When enabled:

The deploy installs the pinned ROCm toolkit (AMD's TheRock tarball) into `/opt/therock-<release>`, moves the
`~/git/Strata` checkout to the pinned tag, builds `build-hip-nemochonk/strata-nemochonk` with that toolkit,
prepares `terminal/.venv`, puts the model files in place and writes `~/git/Strata/nemochonk-iq3_s.json`.
The toolkit archive stays in `/mnt/storage/llm-models/toolchains/`.
Only Strata uses it: the config's `lib_dirs` points at it, and `/opt/rocm` is unchanged.
AMD publishes no checksum for the archive; the pin is the hash of the archive tested on terra.

Model files are pinned by repository revision and SHA-256. The module does not delete existing model data.

## Nemochonk

NemoChonk Nano 95B-A7B (preview). The default is danielcherubini's IQ2R-XL `.rad` with its MTP drafter on
Radiance, in `/mnt/storage/llm-models/radiance/nemochonk-iq2r-xl/`, with the publisher's single-card settings.
30.4 GiB of weights do not fit beside a 131K context, so 1.4 GiB of experts sit in host RAM
(`placement: expert_tiered`). It loads in about 50 s with a warm page cache. EdeaBench pass 1 (2026-12-28,
judged by claude-opus-5-5.r7, scoring v2s8): total 76.4, quality 54.2 of 60, speed 22.2 of 40; decode 161 t/s,
prefill ~7,100 t/s at 32K. The Strata build's mean of three passes was 62.6 (49.5 and 13.1).

The rest of this section is the Strata build: GSQ-RCO IQ3_S, 37 GiB GGUF in `/mnt/storage/llm-models/nemochonk/`.

- **Toolkit:** built with ROCm 7.2.3 it writes gibberish on gfx1201
  ([Strata 11968](https://github.com/Niko1221/Strata/issues/11968)); 7.14.1 is correct. After changing the
  toolkit or Strata pin, read some real output before trusting speed numbers: token counts do not show it.
- **Footprint:** ~31.5 GiB of VRAM and ~40 GiB resident host RAM, so it leaves no room for other GPU work
  and little for heavy CPU jobs. Load takes 80 s with a warm page cache, up to ~8 min cold.
- **Limits:** text only, one request decodes at a time (others wait), 131K context (longer is untested).
  No drafter: the DMTP5 file is not used.

Measured 2026-12-27 (PCIe Gen4 x8, Resizable BAR off): chat decode 89 t/s, agent decode 83 t/s, prefill
~2,900 t/s at 32K. EdeaBench v2.6, judged by claude-opus-5-5.r7:

| Model | Total | Quality (no speed) | Run time, 10 tasks |
|---|---:|---:|---:|
| Nemochonk (mean of three k=1 runs) | 67.3 | 82.5 | 52 min |
| Qwen4 on Radiance | 42.7 | 33.5 | 67 min |
| Qwen3.8 Flash Next IQ2_XS | 26.5 | 24.8 | 81 min |

## llama.cpp (off)

llama.cpp is off: `enabled = false` under `[llama_cpp]` in `versions.toml`.
With it off, the deploy removes `/opt/llama-cpp` and the `llama-cli`/`llama-server` links,
keeps the `~/git/llama.cpp` source, and leaves `/opt/llama-cpp` out of llama-swap's `LD_LIBRARY_PATH`.
The module, its build steps, and the commit pin stay in place.
To use it again: set `enabled = true`, bump `commit` if needed, add a llama.cpp model to `catalog.py`
(its command uses `LLAMA_CPP_SERVER`), and run `just terra`.

## Deploy and update

On Terra, run this command from the dotfiles directory:

```bash
just terra
```

`flake-rebuild terra` remains the normal wrapper for local or remote deployment.
Both entrypoints deploy the full host, including independent tooling.
Hugging Face and Colab retain their existing upgrade behavior.

For software updates, edit `versions.toml` and deploy Terra.
An AI can resolve the selected upstream commits and download hashes directly.
No separate update command or deployment entrypoint is necessary.
Strata release labels and commits must refer to the same revision.
For llama-swap updates, update the version and both architecture hashes together.
For Hermes updates, use the [pinned upgrade procedure](hermes.md#pinned-upgrades).

The initial consolidation preserves the existing software revisions.
The first managed Hermes deploy creates a backup and synchronizes its locked environment.
Later matching deploys skip Hermes runtime preparation.

## Checks

Run the isolated Hermes deployment tests:

```bash
python3 -m unittest discover -s tests -p 'test_ai_*.py' -v
```

These tests use temporary Git checkouts and command adapters.
They do not change the running gateway or install host packages.
They cover repeated deploys, state backups, edited source, failed upgrades, and downgrade refusal.

For a full host preview, run:

```bash
uv run pyinfra --dry @local hosts/linux/terra/main.py
```

The preview gathers host facts but does not run deployment operations.
Some facts require sudo access.
