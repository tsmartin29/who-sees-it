"""The examples in the README are what the tool really prints."""
import os
import re
import sys
import unittest

from context import ROOT, Repo
from test_fixes import BUG, FIX


class TheExamples(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            self.blocks = re.findall(r"^```(\w*)\n(.*?)^```", f.read(), re.S | re.M)
        self.repo = Repo(self)
        self.repo.write("clock.py", BUG)
        self.repo.write("run.py", "import sys\nfrom importlib import import_module\ngetattr(import_module(sys.argv[1][:-3].replace('/', '.')), sys.argv[2])()\n")
        self.repo.commit("start")

    def printed(self, command):
        """The block that starts with this command, without the command, and with every commit called abc."""
        block = next(text for _, text in self.blocks if text.startswith("$ python3 who_sees_it.py " + command))
        return re.sub(r"^[0-9a-f]{9}(?=  )", "abc", block.split("\n", 1)[1], flags=re.M)

    def test_catches(self):
        self.repo.git("checkout", "-q", "-b", "mine")
        before, after = [text for kind, text in self.blocks if kind == "python"]
        self.repo.write("shop/prices.py", before)
        self.repo.commit()
        code, said = self.repo.tool("catches", "main")
        self.assertEqual((code, said), (1, self.printed("catches")))
        self.repo.write("shop/prices.py", before.replace("    except Exception:\n        return []\n", after))
        self.repo.commit()
        code, said = self.repo.tool("catches", "main")
        self.assertEqual(code, 0)
        self.assertIn('seen: the page says "Prices are not loading"', said)

    def test_fixes(self):
        self.repo.git("checkout", "-q", "-b", "mine")
        self.repo.write("clock.py", FIX)
        self.repo.write("tests/test_clock.py", "import clock\n\ndef test_midnight():\n    assert clock.hour(60) == 1\n\ndef test_noon():\n    assert clock.hour(720) == 12\n")
        self.repo.commit(next(text for kind, text in self.blocks if text.startswith("fix: ")))
        code, said = self.repo.tool("fixes", "main", "--prove", sys.executable + " run.py {file} {name}")
        self.assertEqual(code, 1)
        self.assertEqual(re.sub(r"^[0-9a-f]{9}(?=  )", "abc", said, flags=re.M), self.printed("fixes"))

    def test_the_number_of_tests(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            said = int(re.search(r"^(\d+) tests, no packages", f.read(), re.M).group(1))
        self.assertEqual(said, unittest.defaultTestLoader.discover(os.path.join(ROOT, "tests")).countTestCases())


if __name__ == "__main__":
    unittest.main()
