import unittest

import app as app_module


class MeetingDayTests(unittest.TestCase):
    def test_selected_days_are_stored_in_week_order(self):
        self.assertEqual(
            app_module.normalize_meeting_days(["sexta", "segunda", "quarta"]),
            "segunda,quarta,sexta",
        )

    def test_unknown_day_is_rejected(self):
        self.assertEqual(
            app_module.normalize_meeting_days(["segunda", "funday"]),
            "",
        )

    def test_meeting_day_labels_are_displayed(self):
        self.assertEqual(
            app_module.label_meeting_days("segunda,quarta"),
            "Segunda-feira, Quarta-feira",
        )


if __name__ == "__main__":
    unittest.main()
