"""A fix names the test that saw the fault and one for what it could have broken, and --prove takes the fix out to see."""
import os
import shutil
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
                self.assertEqual(self.repo.tool("fixes", start)[0], 1 if asked else 2)

    def test_a_merge_is_not_a_fix(self):
        self.repo.git("checkout", "-q", "-b", "side")
        self.repo.commit("feat: a")
        self.repo.git("checkout", "-q", "main")
        self.repo.git("merge", "-q", "--no-ff", "-m", "fix: join the side", "side")
        self.assertIn("none of the 1 commit between", self.check()[1])

    def test_a_fix_in_the_documentation_needs_no_test(self):
        self.repo.write("README.md", "The clock\n")
        self.repo.write("docs/clock.txt", "The clock\n")
        self.repo.commit("fix: a typo")
        self.assertIn("none of the 1 commit between", self.check()[1])

    def test_your_own_word_for_a_fix(self):
        self.repo.commit("SAFETY: the clock")
        self.assertIn("none of the 1 commit between", self.check()[1])
        self.assertEqual(self.check("--word", "SAFETY")[0], 1)

    def test_how_many_change_no_test(self):
        self.fix()
        self.repo.write("clock.py", FIX + "\n")
        self.repo.commit("fix: the end of the file")
        self.assertIn("2 fixes: 0 name both tests, 2 do not. 1 changes no test file\n", self.check()[1])


class NeverGreenWithoutLooking(WithARepo):
    def test_no_commit_at_all(self):
        code, said = self.repo.tool("fixes", "main")
        self.assertEqual(code, 2)
        self.assertEqual(said, "who-sees-it: nothing to look at, there is no commit between main and HEAD\n")

    def test_no_commit_says_that_it_is_a_fix(self):
        for subject in ("Resolve midnight crash", "Midnight fix", "Closes #12"):
            self.repo.commit(subject)
        code, said = self.check()
        self.assertEqual(code, 2)
        self.assertIn("none of the 3 commits between %s and HEAD says in its first line that it is a fix" % self.base, said)
        self.assertIn("--word", said)

    def test_a_pull_request_without_a_fix_can_be_fine(self):
        self.repo.commit("feat: a second clock")
        code, said = self.check("--allow-none")
        self.assertEqual(code, 0)
        self.assertIn("none of the 1 commit", said)

    def test_the_other_commits_are_counted(self):
        self.fix(RED, STILL)
        self.repo.commit("Midnight fix")
        self.assertIn("1 other commit does not say in its first line that it is a fix", self.check()[1])


class Prove(WithARepo):
    def prove(self, *options):
        return self.check("--prove", PROVE, *options)

    def test_a_proved_fix(self):
        self.fix(RED, STILL)
        code, said = self.prove()
        self.assertEqual(code, 0, said)
        self.assertIn("proved: tests/test_clock.py::Clock.test_midnight goes red without the fix", said)
        self.assertIn("1 fix: 1 proved, 0 not proved, 0 could not be checked\n", said)

    def test_a_test_that_would_not_have_caught_it(self):
        self.fix(RED, STILL, tests=TESTS.replace("clock.hour(1440), 0", "clock.hour(60), 1"))
        code, said = self.prove()
        self.assertEqual(code, 1)
        self.assertIn("tests/test_clock.py::Clock.test_midnight stays green without the fix", said)
        self.assertIn("1 fix: 0 proved, 1 not proved, 0 could not be checked\n", said)

    def test_red_with_the_fix_in_is_not_a_verdict(self):
        """The fix may not work, or the copy may lack something the project needs. The tool cannot know, so it shows what the test printed."""
        for code, name in ((BUG + "\n", "test_midnight"), ("def hour(minutes):\n    return 0\n", "test_noon")):
            with self.subTest(name=name):
                self.repo.git("reset", "-q", "--hard", self.base)
                self.fix(RED, STILL, code=code)
                exit_code, said = self.prove()
                self.assertEqual(exit_code, 2)
                self.assertIn("could not tell: tests/test_clock.py::Clock.%s is red even with the fix in" % name, said)
                self.assertIn("      | AssertionError: ", said)
                self.assertIn("1 fix: 0 proved, 0 not proved, 1 could not be checked\n", said)

    def test_a_command_that_is_the_same_for_both_tests(self):
        self.fix(RED, STILL)
        code, said = self.check("--prove", sys.executable + " {file}")
        self.assertEqual(code, 2)
        self.assertIn("could not tell: the command is the same for both tests. It needs {test}, or {file} and {name}", said)

    def test_a_command_that_is_not_there(self):
        self.fix(RED, STILL)
        code, said = self.check("--prove", "no-such-python -m pytest {test}")
        self.assertEqual(code, 2)
        self.assertIn('who-sees-it: cannot run "no-such-python"', said)
        self.assertNotIn("Traceback", said)

    def test_a_test_runner_that_is_not_installed(self):
        self.fix(RED, STILL)
        code, said = self.check("--prove", sys.executable + " -m no_such_runner {test}")
        self.assertEqual(code, 2)
        self.assertIn("No module named no_such_runner", said)
        self.assertNotIn("not proved: ", said)

    def test_a_project_that_is_installed_in_place(self):
        """`pip install -e` leaves a line that points to the folder you work in. The copy has to come first, or the test runs your own code."""
        self.repo.write("src/clockpkg/__init__.py", BUG)
        self.base = self.repo.commit("a package")
        site = os.path.join(self.repo.dir, "..", os.path.basename(self.repo.dir) + "-site")
        os.makedirs(site)
        self.addCleanup(shutil.rmtree, site)
        with open(os.path.join(site, "sitecustomize.py"), "w") as f:
            f.write("import sys\nsys.path.append(%r)\n" % os.path.join(self.repo.dir, "src"))
        self.repo.write("src/clockpkg/__init__.py", FIX)
        self.repo.write("tests/test_clock.py", TESTS.replace("import clock", "import clockpkg as clock"))
        self.repo.commit("fix: midnight\n\n" + RED + "\n" + STILL)
        os.environ["PYTHONPATH"] = site
        self.addCleanup(os.environ.pop, "PYTHONPATH")
        code, said = self.prove()
        self.assertEqual(code, 0, said)

    def test_a_test_that_never_reads_the_code_in_the_copy(self):
        """It runs an installed or built version, or it tests something else. Green without the fix then means nothing."""
        installed = os.path.join(self.repo.dir, "..", os.path.basename(self.repo.dir) + "-installed")
        os.makedirs(installed)
        self.addCleanup(shutil.rmtree, installed)
        with open(os.path.join(installed, "clock.py"), "w") as f:
            f.write(FIX)
        self.fix(RED, STILL, tests=TESTS.replace("os.path.dirname(os.path.dirname(os.path.abspath(__file__)))", repr(installed)))
        code, said = self.prove()
        self.assertEqual(code, 2)
        self.assertIn("could not tell: tests/test_clock.py::Clock.test_midnight stays green without the fix, but it does not read the changed files", said)

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_libraries_that_are_not_in_git(self):
        self.repo.write(".gitignore", "node_modules/\n")
        self.repo.write("web/package.json", "{}\n")
        self.repo.write("web/clock.js", "const pad = require('pad');\nexports.hour = m => pad(m / 60);\n")
        self.repo.write("web/node_modules/pad/index.js", "module.exports = n => String(n).padStart(2, '0');\n")
        self.base = self.repo.commit("a page with a library")
        self.repo.write("web/clock.js", "const pad = require('pad');\nexports.hour = m => pad(m / 60 % 24);\n")
        self.repo.write("web/clock.test.js", "const { hour } = require('./clock');\nconst want = { 'knows midnight': [1440, '00'], 'knows noon': [720, '12'] }[process.argv[2]];\n"
                                             "if (hour(want[0]) !== want[1]) throw new Error(process.argv[2] + ': ' + hour(want[0]));\n")
        self.repo.commit("fix: midnight\n\nRed-without-fix: web/clock.test.js::knows midnight\nStill-works: web/clock.test.js::knows noon")
        code, said = self.check("--prove", "node {file} {name}")
        self.assertEqual(code, 0, said)
        self.assertTrue(os.path.exists(os.path.join(self.repo.dir, "web/node_modules/pad/index.js")), "the libraries were deleted with the copy")

    def test_something_else_the_copy_needs(self):
        self.repo.write(".gitignore", "local/\n")
        self.repo.write("local/zone.txt", "24")
        self.repo.write("clock.py", "import os\nZONE = int(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'local', 'zone.txt')).read())\n" + BUG)
        self.base = self.repo.commit("a clock with its own file")
        self.fix(RED, STILL, code="import os\nZONE = int(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'local', 'zone.txt')).read())\n" + FIX.replace("24", "ZONE"))
        self.assertEqual(self.prove()[0], 2)
        code, said = self.prove("--link", "local")
        self.assertEqual(code, 0, said)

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
