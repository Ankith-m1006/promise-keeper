import unittest

from pk import tools


class Registry(unittest.TestCase):
    def test_write_needs_preview_and_arguments_are_checked(self):
        with self.assertRaises(ValueError):
            tools.tool("x", "write", "no preview", {"a": "a"})(lambda a: a)
        t = tools.Tool(lambda to, note="": (to, note), "x", "read", "", {"to": "", "note": ""}, ["note"], None)
        self.assertEqual(t.run({"to": 5}), ("5", ""))
        for bad in ({}, {"to": " "}, {"to": "a", "bcc": "b"}):
            with self.assertRaises(ValueError):
                t.check(bad)

    def test_every_write_tool_has_a_preview(self):
        for t in tools.load_all().values():
            if t.kind == "write":
                self.assertTrue(callable(t.preview), t.name)
