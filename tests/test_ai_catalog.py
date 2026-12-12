"""Checks for the Radiance and Strata entries in the model catalog."""

import unittest

from modules.linux.ai.catalog import (
    DEFAULT_CONTEXT,
    DEFAULT_MODEL_ID,
    MODEL_CATALOG,
    RADIANCE,
    RADIANCE_CONTAINER,
    RADIANCE_PORT,
    STRATA_BUILDS,
    radiance_models,
    render_llama_swap_config,
    render_radiance_config,
    render_strata_config,
    strata_models,
)


class CatalogTest(unittest.TestCase):
    """Qwen4 on Radiance is the default; Flash Next on Strata is an option."""

    def test_router_models(self):
        """The router serves the default first and Flash Next as a second entry."""
        config = render_llama_swap_config()
        self.assertEqual(DEFAULT_MODEL_ID, "qwen4-35b-a3b")
        self.assertEqual(
            [m["id"] for m in MODEL_CATALOG], [DEFAULT_MODEL_ID, "qwen3.8-flash-next-iq2_xs"]
        )
        self.assertIn('"qwen4-35b-a3b":', config)
        self.assertIn('"qwen3.8-flash-next-iq2_xs":', config)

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

    def test_each_strata_model_uses_its_geometry_build(self):
        """Only Flash Next is on Strata, on its own geometry build."""
        for model in strata_models():
            config = render_strata_config(model)
            geometry = model["strata"]["geometry"]
            self.assertEqual(config["exe"], f"{STRATA_BUILDS[geometry]}/strata")
        self.assertEqual({m["strata"]["geometry"] for m in strata_models()}, {"flash_next"})
        self.assertNotIn("q4_lite", STRATA_BUILDS)

    def test_qfn_config_keys(self):
        """The Flash Next config keeps its MTP drafter and the HIP tuning file."""
        config = render_strata_config(strata_models()[0])
        self.assertEqual(config["drafting"], "mtp")
        self.assertIn("--mtp", config["args"])
        self.assertIn("STRATA_HIPBLASLT_TUNING", config["env"])


if __name__ == "__main__":
    unittest.main()
