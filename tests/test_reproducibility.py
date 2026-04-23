import unittest
from pathlib import Path

from scripts.verify_reproducibility import verify


class TestReproducibility(unittest.TestCase):
    def test_full_reproducibility_pipeline(self):
        root = Path(__file__).resolve().parents[1]
        config_path = root / "analysis_config.json"
        # This rebuilds artifacts and validates checksums + cross-table consistency.
        verify(config_path=config_path, rebuild=True)


if __name__ == "__main__":
    unittest.main()
