"""The examples in the README are what the tool really prints."""
import os
import re
import sys
import unittest

from context import ROOT, Repo
from test_fixes import BUG, FIX


# Runs one test and prints what pytest prints, because pytest may not be installed here.
RUN = """import sys
from importlib import import_module
try:
    getattr(import_module(sys.argv[1][:-3].replace('/', '.')), sys.argv[2])()
except AssertionError:
    print('''F                                                                        [100%]
=================================== FAILURES ===================================
________________________________ test_midnight _________________________________

    def test_midnight():
>       assert clock.hour(1440) == 0
E       assert 24 == 0
E        +  where 24 = <function hour at 0x1094e6e80>(1440)
E        +    where <function hour at 0x1094e6e80> = clock.hour

tests/test_clock.py:4: AssertionError
=========================== short test summary info ============================
FAILED tests/test_clock.py::test_midnight - assert 24 == 0
1 failed in 0.01s''')
    sys.exit(1)
"""


class TheExamples(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            self.blocks = re.findall(r"^```(\w*)\n(.*?)^```", f.read(), re.S | re.M)
        self.repo = Repo(self)
        self.repo.write("clock.py", BUG)
        self.repo.write("run.py", RUN)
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
        for minutes, hour, want in ((60, 1, self.printed("fixes")), (1440, 0, "abc" + next(text for _, text in self.blocks if "    proved: " in text)[9:])):
            self.repo.git("reset", "-q", "--hard", "main")
            self.repo.write("clock.py", FIX)
            self.repo.write("tests/test_clock.py", "import clock\n\ndef test_midnight():\n    assert clock.hour(%d) == %d\n\ndef test_noon():\n    assert clock.hour(720) == 12\n" % (minutes, hour))
            self.repo.commit(next(text for kind, text in self.blocks if text.startswith("fix: ")))
            code, said = self.repo.tool("fixes", "main", "--prove", sys.executable + " run.py {file} {name}")
            self.assertEqual(code, 1 if minutes == 60 else 0)
            self.assertEqual(re.sub(r"^[0-9a-f]{9}(?=  )", "abc", said, flags=re.M), want)

    def test_the_number_of_tests(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            said = int(re.search(r"^(\d+) tests, no packages", f.read(), re.M).group(1))
        self.assertEqual(said, unittest.defaultTestLoader.discover(os.path.join(ROOT, "tests")).countTestCases())


if __name__ == "__main__":
    unittest.main()
