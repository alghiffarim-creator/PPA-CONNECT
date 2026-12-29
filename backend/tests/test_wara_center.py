import os
import unittest
from unittest.mock import patch

from app import wara


class CenterTests(unittest.TestCase):
    def test_reference_only(self):
        projection = {"referenceLatLon": [0, 0], "metresPerDegreeLatLon": [100, 200]}
        plan = {"projection": projection}
        with patch.object(wara, "PLAN", plan), patch.dict(os.environ, {"PPA_WARA_F_CENTER": "-0.1,0.2"}):
            with patch.object(wara, "project_fix", return_value=(555, 221.5, "local")) as project:
                self.assertEqual(wara.building_centers(), {
                    "F": {"north": -10, "east": 40, "x": 555, "y": 221.5}
                })
                project.assert_called_once_with(-10, 40)
            for result in [(555, 221.5, "global"), (535, 221, "local"), (555, 300, "local")]:
                with patch.object(wara, "project_fix", return_value=result):
                    self.assertEqual(wara.building_centers(), {})
            for val in ["", "nan,0", "0,inf", "-91,0", "1,2,3", "0"]:
                os.environ["PPA_WARA_F_CENTER"] = val
                self.assertEqual(wara.building_centers(), {})
            self.assertEqual(plan, {"projection": projection})
