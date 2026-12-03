import unittest
from unittest import mock

import restart_buttons as rb


class Done:
    def __init__(self, rc):
        self.returncode = rc


class T(unittest.TestCase):
    def setUp(self):
        rb._LAST.clear()

    def test_unknown_target(self):
        self.assertFalse(rb.trigger("nope")["ok"])

    def test_runs_task_then_rate_limits(self):
        with mock.patch.object(rb, "_schtasks", return_value=Done(0)) as m:
            self.assertTrue(rb.trigger("scanner", now=1000.0)["ok"])
            self.assertEqual(m.call_args[0], ("/Run", "/TN", "APlus_Restart_Scanner"))
            self.assertFalse(rb.trigger("scanner", now=1010.0)["ok"])
            self.assertTrue(rb.trigger("dashboard", now=1010.0)["ok"])
            self.assertTrue(rb.trigger("scanner", now=1100.0)["ok"])

    def test_missing_task_says_not_set_up(self):
        with mock.patch.object(rb, "_schtasks", return_value=Done(1)):
            r = rb.trigger("dashboard", now=5000.0)
        self.assertFalse(r["ok"])
        self.assertIn("setup_restart_tasks", r["message"])
        self.assertNotIn("dashboard", rb._LAST)

    def test_inject_once(self):
        h = "<html><body>x</body></html>"
        once = rb.inject(h)
        self.assertIn('id="aplus-restart"', once)
        self.assertEqual(rb.inject(once), once)
        self.assertEqual(rb.inject("no body"), "no body")


if __name__ == "__main__":
    unittest.main()
