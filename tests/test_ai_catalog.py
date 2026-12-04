"""Checks for the Strata entries in the model catalog."""

import unittest

from modules.linux.ai.catalog import (
    DEFAULT_MODEL_ID,
    MODEL_CATALOG,
    STRATA_BUILDS,
    render_llama_swap_config,
    render_strata_config,
    strata_models,
)


class CatalogTest(unittest.TestCase):
    """Qwen4 is the only model."""

    def test_only_default_is_served(self):
        """The router config has exactly one model."""
        config = render_llama_swap_config()
        self.assertEqual(DEFAULT_MODEL_ID, "qwen4-35b-a3b")
        self.assertIn('"qwen4-35b-a3b":', config)
        self.assertEqual([m["id"] for m in MODEL_CATALOG], [DEFAULT_MODEL_ID])
        self.assertNotIn("flash-next", config)
        self.assertEqual(MODEL_CATALOG[0]["id"], DEFAULT_MODEL_ID)

    def test_each_model_uses_its_geometry_build(self):
        """The engine in each config matches the model's geometry."""
        for model in strata_models():
            config = render_strata_config(model)
            geometry = model["strata"]["geometry"]
            self.assertEqual(config["exe"], f"{STRATA_BUILDS[geometry]}/strata")
        builds = {model["strata"]["geometry"] for model in strata_models()}
        self.assertEqual(builds, {"q4_lite"})

    def test_qwen4_config_keys(self):
        """The Qwen4 config keeps the tested MTP and arch keys."""
        config = render_strata_config(strata_models()[0])
        self.assertEqual(config["arch"], "qwen4exp_q4_lite")
        self.assertEqual(config["qwen4_mtp_mode"], "on")
        self.assertEqual(config["qwen4_mtp_spec"], 3)
        self.assertIn("STRATA_HIPBLASLT_TUNING", config["env"])


if __name__ == "__main__":
    unittest.main()
