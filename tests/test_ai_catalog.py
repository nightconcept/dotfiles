"""Checks for the model catalog."""

import unittest

from modules.linux.ai.catalog import (
    DEFAULT_CONTEXT,
    DEFAULT_MODEL_ID,
    MODEL_CATALOG,
    NEMOCHONK_ID,
    NEMOCHONK_RADIANCE_ID,
    QWEN4_CONTEXT,
    QWEN4_ID,
    RADIANCE,
    RADIANCE_CONTAINER,
    RADIANCE_PORT,
    STRATA_CATALOG,
    STRATA_ENABLED,
    STRATA_ROCM_DIR,
    radiance_models,
    render_llama_swap_config,
    render_radiance_config,
    render_strata_config,
)


class CatalogTest(unittest.TestCase):
    """Nemochonk on Radiance is the default; Qwen4 stays available and Strata is off."""

    def test_router_models(self):
        """The router serves the default and Qwen4, and no Strata entry."""
        config = render_llama_swap_config()
        self.assertEqual(DEFAULT_MODEL_ID, NEMOCHONK_RADIANCE_ID)
        ids = [NEMOCHONK_RADIANCE_ID, QWEN4_ID]
        self.assertEqual([m["id"] for m in MODEL_CATALOG], ids)
        for model_id in ids:
            self.assertIn(f'"{model_id}":', config)
        self.assertFalse(STRATA_ENABLED)
        self.assertNotIn(NEMOCHONK_ID, config)

    def test_nemochonk_runs_on_the_pinned_toolkit(self):
        """The config points at the built engine, the pinned ROCm and the pinned model files."""
        (model,) = STRATA_CATALOG
        config = render_strata_config(model)
        self.assertEqual(config["lib_dirs"], [f"{STRATA_ROCM_DIR}/lib"])
        self.assertTrue(config["exe"].endswith("/build-hip-nemochonk/strata-nemochonk"))
        self.assertIn(str(DEFAULT_CONTEXT), config["args"])
        entries = [e for group in model["strata"]["files"].values() for e in group]
        for entry in entries:
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
            self.assertRegex(entry["url"], r"/resolve/[0-9a-f]{40}/")

    def test_qwen4_runs_on_radiance(self):
        """Qwen4 is a pinned Docker image behind a fixed port, stopped by name."""
        _, model = radiance_models()
        self.assertEqual(model["id"], QWEN4_ID)
        self.assertIn(RADIANCE["image"], model["cmd"])
        self.assertIn("@sha256:", RADIANCE["image"])
        self.assertIn("memlock=-1:-1", model["cmd"])
        self.assertIn(f"--name {RADIANCE_CONTAINER}", model["cmd"])
        self.assertEqual(model["proxy"], f"http://127.0.0.1:{RADIANCE_PORT}")
        config = render_llama_swap_config()
        self.assertIn(f'cmdStop: "docker stop -t 30 {RADIANCE_CONTAINER}"', config)
        self.assertIn(f'useModelName: "{QWEN4_ID}"', config)

    def test_radiance_yaml(self):
        """The YAML names the model as llama-swap sends it and keeps the tested settings."""
        yaml = render_radiance_config(radiance_models()[1])
        self.assertIn(f"port: {RADIANCE_PORT}", yaml)
        self.assertIn(f"  {QWEN4_ID}:\n", yaml)
        self.assertIn("draft-window: adaptive", yaml)
        self.assertIn("thinking-token-budget: 12288", yaml)
        self.assertIn(f"max-model-len: {QWEN4_CONTEXT}", yaml)
        self.assertIn("kv-cache-dtype: i8", yaml)

    def test_default_radiance_model(self):
        """Nemochonk runs its own pinned image with the benchmarked settings."""
        model = radiance_models()[0]
        self.assertEqual(model["id"], DEFAULT_MODEL_ID)
        self.assertIn(RADIANCE["nemochonk"]["image"], model["cmd"])
        self.assertIn("@sha256:", RADIANCE["nemochonk"]["image"])
        self.assertIn(f"/configs/{DEFAULT_MODEL_ID}.yaml", model["cmd"])
        yaml = render_radiance_config(model)
        self.assertIn("memory: {gpu-headroom-mib: 96, host-headroom-mib: 4096}", yaml)
        self.assertIn("placement: expert_tiered", yaml)
        self.assertIn(f"max-model-len: {DEFAULT_CONTEXT}", yaml)
        self.assertIn("reasoning-effort: high", yaml)


if __name__ == "__main__":
    unittest.main()
