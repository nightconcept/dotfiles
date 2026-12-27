"""Checks for the model catalog."""

import unittest

from modules.linux.ai.catalog import (
    DEFAULT_CONTEXT,
    DEFAULT_MODEL_ID,
    MODEL_CATALOG,
    RADIANCE,
    RADIANCE_CONTAINER,
    RADIANCE_PORT,
    radiance_models,
    render_llama_swap_config,
    render_radiance_config,
    strata_models,
)


class CatalogTest(unittest.TestCase):
    """Qwen4 on Radiance is the only served model."""

    def test_router_models(self):
        """The router serves only the default; Flash Next is archived."""
        config = render_llama_swap_config()
        self.assertEqual(DEFAULT_MODEL_ID, "qwen4-35b-a3b")
        self.assertEqual([m["id"] for m in MODEL_CATALOG], [DEFAULT_MODEL_ID])
        self.assertIn('"qwen4-35b-a3b":', config)
        self.assertEqual(strata_models(), [])

    def test_qwen4_runs_on_radiance(self):
        """Qwen4 is a pinned Docker image behind a fixed port, stopped by name."""
        (model,) = radiance_models()
        self.assertEqual(model["id"], DEFAULT_MODEL_ID)
        self.assertIn(RADIANCE["image"], model["cmd"])
        self.assertIn("@sha256:", RADIANCE["image"])
        self.assertIn("memlock=-1:-1", model["cmd"])
        self.assertIn(f"--name {RADIANCE_CONTAINER}", model["cmd"])
        self.assertEqual(model["proxy"], f"http://127.0.0.1:{RADIANCE_PORT}")
        config = render_llama_swap_config()
        self.assertIn(f'cmdStop: "docker stop -t 30 {RADIANCE_CONTAINER}"', config)
        self.assertIn(f'useModelName: "{DEFAULT_MODEL_ID}"', config)

    def test_radiance_yaml(self):
        """The YAML names the model as llama-swap sends it and keeps the tested settings."""
        yaml = render_radiance_config(radiance_models()[0])
        self.assertIn(f"port: {RADIANCE_PORT}", yaml)
        self.assertIn(f"  {DEFAULT_MODEL_ID}:\n", yaml)
        self.assertIn("draft-window: adaptive", yaml)
        self.assertIn("thinking-token-budget: 12288", yaml)
        self.assertIn(f"max-model-len: {DEFAULT_CONTEXT}", yaml)
        self.assertIn("kv-cache-dtype: i8", yaml)


if __name__ == "__main__":
    unittest.main()
