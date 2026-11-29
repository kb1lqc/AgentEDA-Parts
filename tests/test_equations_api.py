"""Contract of the public API that the Blocks repo's wrapper relies on. A signature or constant change here needs a
coordinated change in AgentEDA-Blocks (its tools/equations.py wrapper and tests); update both in the same release."""
import inspect
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib import equations as E  # noqa: E402

SIGNATURES = {
    "scaffold_record": "(calc_module, fn, eqs=())",
    "lint_equation": "(eq, by_id=None)",
    "lint_notes": "(eq, by_id=None)",
    "parse_value": "(text)",
    "dossier": "(eqs, by_id=None)",
    "probe": "(eq, **kwargs)",
    "pin_matches_ci": "(root)",
}
CONSTANTS = {"PINNED_PYTHON": (3, 12), "HASH_INCLUDES_PRIVATE": True}


class Api(unittest.TestCase):
    def test_signatures(self):
        self.assertEqual({n: str(inspect.signature(getattr(E, n))) for n in SIGNATURES}, SIGNATURES)

    def test_constants(self):
        self.assertEqual({n: getattr(E, n) for n in CONSTANTS}, CONSTANTS)


if __name__ == "__main__":
    unittest.main()
