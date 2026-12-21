"""Clasificación espacial sin base: límites de precisión y etiquetas."""
import unittest

from app.territory import PRECISION_LIMIT_M, VALIDATIONS


class TerritoryLabels(unittest.TestCase):
    def test_validations_cover_f06_cases(self):
        for key in ("sin_ubicacion", "sin_geocerca", "interior", "tolerancia", "exclusion",
                    "exterior", "ambiguo", "precision_baja"):
            self.assertIn(key, VALIDATIONS)

    def test_precision_limit(self):
        self.assertEqual(PRECISION_LIMIT_M, 100.0)


if __name__ == "__main__":
    unittest.main()
