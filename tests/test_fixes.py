"""A fix names the test that saw the fault and one for what it could have broken, and --prove takes the fix out to see."""
import os
import sys
import unittest

from context import Repo

BUG = "def hour(minutes):\n    return minutes // 60\n"
FIX = "def hour(minutes):\n    return minutes // 60 % 24\n"
TESTS = '''import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clock

class Clock(unittest.TestCase):
    def test_midnight(self):
        self.assertEqual(clock.hour(1440), 0)

    def test_noon(self):
        self.assertEqual(clock.hour(720), 12)

if __name__ == "__main__":
    unittest.main()
'''
RED = "Red-without-fix: tests/test_clock.py::Clock.test_midnight"
STILL = "Still-works: tests/test_clock.py::Clock.test_noon"
PROVE = "%s {file} {name}" % sys.executable


class WithARepo(unittest.TestCase):
    def setUp(self):
        self.repo = Repo(self)
        self.repo.write("clock.py", BUG)
        self.base = self.repo.commit("clock")

    def fix(self, *lines, subject="fix: midnight is hour 0, not 24", code=FIX, tests=TESTS):
        self.repo.write("clock.py", code)
        self.repo.write("tests/test_clock.py", tests)
        return self.repo.commit("\n".join([subject, "", *lines]))

    def check(self, *options):
        return self.repo.tool("fixes", self.base, *options)


class AFixNamesTwoTests(WithARepo):
    def test_both_named(self):
        self.fix(RED, STILL)
        code, said = self.check()
        self.assertEqual(code, 0, said)
        self.assertIn("1 fix: 1 names both tests, 0 do not\n", said)

    def test_none_named(self):
        commit = self.fix()
        code, said = self.check()
        self.assertEqual(code, 1)
        self.assertIn(commit[:9] + "  fix: midnight is hour 0, not 24", said)
        self.assertIn('no line "Red-without-fix: path/to/test::name"', said)
        self.assertIn('no line "Still-works: path/to/test::name"', said)

    def test_one_missing(self):
        self.fix(RED)
        code, said = self.check()
        self.assertEqual(code, 1)
        self.assertNotIn("Red-without-fix: path", said)
        self.assertIn('no line "Still-works: path/to/test::name"', said)

    def test_a_test_that_is_not_there(self):
        self.fix(RED.replace("midnight", "new_year"), STILL.replace("test_clock", "test_watch"))
        code, said = self.check()
        self.assertEqual(code, 1)
        self.assertIn("there is no tests/test_clock.py::Clock.test_new_year", said)
        self.assertIn("there is no tests/test_watch.py::Clock.test_noon", said)

    def test_one_test_cannot_be_both(self):
        self.fix(RED, RED.replace("Red-without-fix", "Still-works"))
        code, said = self.check()
        self.assertEqual(code, 1)
        self.assertIn("the same test twice", said)

    def test_a_name_with_spaces(self):
        """In JavaScript the name of a test is a sentence."""
        self.repo.write("clock.js", "exports.hour = m => m / 60 % 24;\n")
        self.repo.write("clock.test.js", "it('knows midnight', () => {});\nit('knows noon (12)', () => {});\n")
        self.repo.commit("fix: midnight\n\nRed-without-fix: clock.test.js::knows midnight\nStill-works: clock.test.js::knows noon (12)")
        self.assertEqual(self.check()[0], 0)

    def test_which_commits_are_fixes(self):
        for subject, asked in (("fix: a", 1), ("fix(ui): a", 1), ("Fix the clock", 1), ("Fixed #35 -- the clock", 1), ("Fixes the clock", 1),
                               ("bugfix: a", 1), ("Hotfix a", 1), ("ui: fix the clock", 1), ("feat: a", 0), ("fixture for the clock", 0),
                               ("Fixed-width numbers", 0), ("Prefix the clock", 0)):
            with self.subTest(subject=subject):
                start = self.repo.commit("start")
                self.repo.commit(subject)
                self.assertEqual(self.repo.tool("fixes", start)[0], asked)

    def test_a_merge_is_not_a_fix(self):
        self.repo.git("checkout", "-q", "-b", "side")
        self.repo.commit("feat: a")
        self.repo.git("checkout", "-q", "main")
        self.repo.git("merge", "-q", "--no-ff", "-m", "fix: join the side", "side")
        self.assertEqual(self.check()[0], 0)

    def test_a_fix_in_the_documentation_needs_no_test(self):
        self.repo.write("README.md", "The clock\n")
        self.repo.write("docs/clock.txt", "The clock\n")
        self.repo.commit("fix: a typo")
        self.assertEqual(self.check()[0], 0)
        self.assertIn("0 fixes", self.check()[1])

    def test_your_own_word_for_a_fix(self):
        self.repo.commit("SAFETY: the clock")
        self.assertEqual(self.check()[0], 0)
        self.assertEqual(self.check("--word", "SAFETY")[0], 1)

    def test_how_many_change_no_test(self):
        self.fix()
        self.repo.write("clock.py", FIX + "\n")
        self.repo.commit("fix: the end of the file")
        self.assertIn("2 fixes: 0 name both tests, 2 do not. 1 changes no test file\n", self.check()[1])


class Prove(WithARepo):
    def prove(self, *options):
        return self.check("--prove", PROVE, *options)

    def test_a_proved_fix(self):
        self.fix(RED, STILL)
        code, said = self.prove()
        self.assertEqual(code, 0, said)
        self.assertIn("proved: tests/test_clock.py::Clock.test_midnight goes red without the fix", said)
        self.assertIn("1 fix: 1 proved, 0 not proved\n", said)

    def test_a_test_that_would_not_have_caught_it(self):
        self.fix(RED, STILL, tests=TESTS.replace("clock.hour(1440), 0", "clock.hour(60), 1"))
        code, said = self.prove()
        self.assertEqual(code, 1)
        self.assertIn("tests/test_clock.py::Clock.test_midnight stays green without the fix", said)
        self.assertIn("1 fix: 0 proved, 1 not proved\n", said)

    def test_a_fix_that_does_not_fix_it(self):
        self.fix(RED, STILL, code=BUG + "\n")
        code, said = self.prove()
        self.assertEqual(code, 1)
        self.assertIn("tests/test_clock.py::Clock.test_midnight is red with the fix in", said)

    def test_a_fix_that_broke_something_else(self):
        self.fix(RED, STILL, code="def hour(minutes):\n    return 0\n")
        code, said = self.prove()
        self.assertEqual(code, 1)
        self.assertIn("tests/test_clock.py::Clock.test_noon is red with the fix in", said)

    def test_a_second_test_of_the_same_fault_does_not_show_that_something_still_works(self):
        self.fix(RED, STILL, tests=TESTS.replace("clock.hour(720), 12", "clock.hour(1500), 1"))
        code, said = self.prove()
        self.assertEqual(code, 1)
        self.assertIn("tests/test_clock.py::Clock.test_noon was red before the fix too", said)

    def test_red_only_because_something_new_is_missing(self):
        """The test calls a function the fix brought along. Without the fix it cannot run, so it never saw the fault."""
        self.fix(RED, STILL, code=FIX + "\ndef at(minutes):\n    return hour(minutes)\n", tests=TESTS.replace("clock.hour(1440)", "clock.at(1440)"))
        code, said = self.prove()
        self.assertEqual(code, 1)
        self.assertIn("is red only because something new is missing", said)

    def test_files_the_fix_added_or_deleted(self):
        self.repo.write("wrap.py", "LIMIT = 100\n")
        self.repo.write("clock.py", "from wrap import LIMIT\ndef hour(minutes):\n    return minutes // 60 % LIMIT\n")
        self.base = self.repo.commit("clock with a wrap")
        self.repo.git("rm", "-q", "wrap.py")
        self.repo.write("day.py", "HOURS = 24\n")
        self.fix(RED, STILL, code="from day import HOURS\ndef hour(minutes):\n    return minutes // 60 % HOURS\n")
        code, said = self.prove()
        self.assertEqual(code, 0, said)

    def test_a_fault_that_never_ends(self):
        self.repo.write("clock.py", "def hour(minutes):\n    while minutes >= 1440:\n        pass\n    return minutes // 60\n")
        self.base = self.repo.commit("a clock that hangs")
        self.fix(RED, STILL)
        code, said = self.prove("--seconds", "3")
        self.assertEqual(code, 0, said)

    def test_a_fix_of_the_same_length_in_the_same_second(self):
        """Python keeps compiled files and knows them by their length and second, so the fix could live on in one."""
        self.repo.write("clock.py", FIX.replace("24", "99"))
        self.base = self.repo.commit("a clock with 99 hours")
        self.fix(RED, STILL)
        code, said = self.prove()
        self.assertEqual(code, 0, said)

    def test_only_tests_changed(self):
        self.fix(RED, STILL, code=BUG)
        code, said = self.prove()
        self.assertEqual(code, 1)
        self.assertIn("changes nothing but tests", said)

    def test_your_own_files_are_not_touched(self):
        self.fix(RED, STILL)
        self.repo.write("clock.py", "half done\n")
        before = self.repo.git("status", "--porcelain")
        self.prove()
        self.assertEqual(self.repo.git("status", "--porcelain"), before)
        self.assertEqual(len(self.repo.git("worktree", "list").splitlines()), 1)

    def test_a_commit_message_cannot_run_a_command(self):
        self.fix(RED + "; touch pwned", STILL.replace("Clock.test_noon", "--help"), tests=TESTS + "# --help\n")
        code, said = self.prove()
        self.assertEqual(code, 1)
        self.assertFalse([f for _, _, files in os.walk(self.repo.dir) for f in files if f == "pwned"])
        self.assertIn("there is no tests/test_clock.py::--help", said)


if __name__ == "__main__":
    unittest.main()
