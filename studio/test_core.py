import unittest
from core import rank_windows, bounds, replace_tokens, local_json, STYLES

class CoreTests(unittest.TestCase):
    def test_rank_nonoverlapping(self):
        result=rank_windows([(10,.9,"first"),(12,.8,"overlap"),(30,.7,"second")],40,2)
        self.assertEqual(len(result),2)
        self.assertEqual([x.label for x in result],["first","second"])
        self.assertLessEqual(result[0].end,result[1].start)
    def test_bounds(self):
        self.assertEqual(bounds(0,5,10),(0,5))
        for a,b in [(-1,5),(5,5),(0,11),(float("nan"),5)]:
            with self.assertRaises(ValueError):
                bounds(a,b,10)
    def test_tokens(self):
        self.assertEqual(replace_tokens({"x":["__VIDEO__",{"y":"__PROMPT__"}],"z":"unchanged"},
             {"__VIDEO__":"clip.mp4","__PROMPT__":"anime"}),
             {"x":["clip.mp4",{"y":"anime"}],"z":"unchanged"})
    def test_remote_port_rejected(self):
        with self.assertRaises(ValueError):
            local_json(443,"/anything")
    def test_style_label(self):
        self.assertIn("Anime-inspired (filter only)",STYLES)

if __name__ == "__main__":
    unittest.main()
