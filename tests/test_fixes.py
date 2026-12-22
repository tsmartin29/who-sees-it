"""A fix names the test that saw the fault and one for what it could have broken, and --prove takes the fix out to see."""
import os
import shutil
import signal
import sys
import unittest

from context import Repo
import who_sees_it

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
BESIDE = TESTS.replace("os.path.dirname(os.path.dirname(os.path.abspath(__file__)))", "os.path.dirname(os.path.abspath(__file__))")
LISTED = """import subprocess, sys
if sys.argv[2] not in open(%r).read().split():
    print(%r)
    sys.exit(%d)
sys.exit(subprocess.call([sys.executable, *sys.argv[1:]]))
"""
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

    def test_however_the_two_lines_are_written(self):
        for red, still in ((RED.lower(), STILL.lower()), ("  " + RED, "\t" + STILL), (RED + "\r", STILL + " \r"), ("* " + RED, "- " + STILL)):
            with self.subTest(red=red):
                self.repo.git("reset", "-q", "--hard", self.base)
                self.fix(red, still)
                self.assertEqual(self.check()[0], 0, self.check()[1])

    def test_a_path_with_a_space(self):
        self.repo.write("my tests/test_clock.py", TESTS)
        self.fix(RED.replace("tests/", "my tests/"), STILL.replace("tests/", "my tests/"))
        self.assertEqual(self.check()[0], 0, self.check()[1])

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
        self.assertIn("    proved: tests/test_clock.py::Clock.test_midnight goes red without the change to clock.py, "
                      "and tests/test_clock.py::Clock.test_noon stays green. Red looks like this:\n", said)
        self.assertIn("      | AssertionError: 24 != 0\n", said)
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

    def start_again(self):
        self.repo.git("reset", "-q", "--hard", self.repo.git("rev-list", "--max-parents=0", "HEAD"))
        self.repo.git("clean", "-q", "-d", "-f", "-x")

    def comment_only(self, test_file="tests/test_clock.py", tests=None, before=(), after=()):
        """A "fix" that changes only a comment, beside a new test that was green all along. It must never be called proved.
        before, after: other files, as they are before this commit and in it."""
        tests = tests or (TESTS if "/" in test_file else BESIDE)
        self.repo.write("clock.py", FIX)
        self.repo.write(test_file, tests.replace("    def test_midnight", "    def not_yet"))
        for path, text in before:
            self.repo.write(path, text)
        self.base = self.repo.commit("a clock that is right")
        self.repo.write("clock.py", FIX + "# midnight is hour 0\n")
        self.repo.write(test_file, tests)
        for path, text in after:
            self.repo.write(path, text)
        self.repo.commit("fix: midnight\n\nRed-without-fix: %s::Clock.test_midnight\nStill-works: %s::Clock.test_noon" % (test_file, test_file))

    def test_the_file_with_the_named_test_is_never_taken_out(self):
        for test_file in ("check_clock.py", "clock_check.py", "clock-tests.py", "ClockTest.py", "TestClock.py"):
            with self.subTest(test_file=test_file):
                self.start_again()
                self.comment_only(test_file)
                code, said = self.prove()
                self.assertEqual(code, 1, said)
                self.assertIn("not proved: %s::Clock.test_midnight stays green without the fix" % test_file, said)
                self.assertNotIn("no test file", said)

    def test_a_named_test_in_a_file_with_any_name(self):
        """The tool cannot see from the name whether there is code in it as well."""
        self.comment_only("midnight.py")
        code, said = self.prove()
        self.assertEqual(code, 2, said)
        self.assertIn("could not tell: midnight.py::Clock.test_midnight stays green without the change to clock.py, but midnight.py was left as it is, because the test is in it", said)

    def test_code_and_test_in_one_file(self):
        """As in Rust. The fix cannot be taken out without the test, so red would mean nothing."""
        one = "import unittest\n%s\nclass Clock(unittest.TestCase):\n    def test_noon(self): self.assertEqual(hour(720), 12)\n%s\nif __name__ == '__main__': unittest.main()\n"
        midnight = "    def test_midnight(self): self.assertEqual(hour(1440), 0)\n"
        for path in ("clock.py", "checkout.py", "latest.py"):
            with self.subTest(path=path):
                self.start_again()
                self.repo.write(path, one % (FIX, ""))
                self.base = self.repo.commit("one file")
                self.repo.write(path, one % ("# right\n" + FIX, midnight))
                self.repo.commit("fix: midnight\n\nRed-without-fix: %s::Clock.test_midnight\nStill-works: %s::Clock.test_noon" % (path, path))
                code, said = self.prove()
                self.assertEqual(code, 2, said)
                self.assertIn("could not tell: the fix and its test are in the same file (%s)" % path, said)

    def test_a_new_test_that_has_to_be_in_a_list(self):
        """Many projects name their tests in a build file. Without its line the new test cannot run, and red says nothing about the code."""
        for path in ("Makefile", "package.json", "jest.config.js", "test_list.sh", "src/AllTests.java", "data/list.txt"):
            with self.subTest(path=path):
                self.start_again()
                self.comment_only(before=[("run.py", LISTED % (path, "no such test", 1)), (path, "Clock.test_noon\n")], after=[(path, "Clock.test_noon Clock.test_midnight\n")])
                code, said = self.check("--prove", sys.executable + " run.py {file} {name}")
                self.assertEqual(code, 2, said)
                self.assertIn("could not tell: tests/test_clock.py::Clock.test_midnight goes red only when %s is as it was before" % path, said)

    def test_a_helper_that_only_tests_use(self):
        """The new test needs the new helper. That says nothing about the comment in clock.py."""
        for path in ("Clock.Tests/helper.py", "integration-tests/helper.py", "ClockUITests/helper.py", "tools/mocks/helper.py", "fake_clock.py", "ClockMock.py", "src/__mocks__/helper.py"):
            with self.subTest(path=path):
                self.start_again()
                self.comment_only(tests=TESTS.replace("clock.hour(1440)", "clock.hour(int(open(%r).read()))" % path), before=[(path, "1500")], after=[(path, "1440")])
                code, said = self.prove()
                self.assertEqual(code, 2, said)
                self.assertIn("goes red only when %s is as it was before too" % path, said)

    def test_messages_that_something_is_missing_or_cannot_be_built(self):
        missing = ("ImportError: cannot import name 'at' from 'clock'", "AttributeError: module 'clock' has no attribute 'at'", "AttributeError: 'Clock' object has no attribute 'at'",
                   "AttributeError: <module 'clock' from 'clock.py'> does not have the attribute 'at'", "TypeError: hour() got an unexpected keyword argument 'zone'", "TypeError: hour() takes 1 positional argument but 2 were given",
                   "E       fixture 'late_clock' not found", "TypeError: clock.at is not a function", "ReferenceError: at is not defined", "SyntaxError: The requested module './clock.js' does not provide an export named 'at'",
                   "clock.test.ts:3:10 - error TS2305: Module '\"./clock\"' has no exported member 'at'.", "SyntaxError: Identifier 'at' has already been declared", "undefined method 'at' for an instance of Clock (NoMethodError)",
                   "uninitialized constant Clock (NameError)", "test.c:3:112: error: call to undeclared function 'at'", "Undefined symbols for architecture arm64:\n  \"_at\"", "undefined reference to `at'", "duplicate symbol '_late' in:",
                   "multiple definition of `late'", "error[E0425]: cannot find function `at` in module `clock`", "./clock_test.go:9:5: undefined: at", "ClockTest.java:7: error: cannot find symbol", "e: ClockTest.kt: (7, 5): Unresolved reference: at",
                   "ClockTests.swift:7:9: error: cannot find 'at' in scope", "ClockTests.cs(7,5): error CS0117: 'Clock' does not contain a definition for 'At'", "Call to undefined function at()", "sqlite3.OperationalError: no such column: zone",
                   "Undefined subroutine &Clock::at called at t/clock.t line 1.", "Can't locate object method \"at\" via package \"Clock\"", "run.sh: line 3: at_night: command not found", "tests/run.sh: 3: at_night: not found",
                   "attempt to call a nil value (global 'at')", "error: value at is not a member of object Clock", "Error: The method 'at' isn't defined for the class 'Clock'.", "groovy.lang.MissingMethodException: No signature of method: Clock.at()",
                   "could not find function \"at\"", "UndefVarError: `at` not defined", "Unable to resolve symbol: at in this context", "-[Clock at]: unrecognized selector sent to instance 0x0", "'at' is not recognized as an internal or external command")
        a_fault = ("AssertionError: 24 not found in [0]", "AttributeError: 'NoneType' object has no attribute 'hour'", "NoMethodError: undefined method 'upcase' for nil", "NoMethodError: undefined method `upcase' for nil:NilClass",
                   "TypeError: Cannot read properties of undefined (reading 'hour')", "expected undefined to equal 0", "clock_test.c:12: error: Failure!", "ClockTests.swift:12: error: -[ClockTests testMidnight] : XCTAssertEqual failed: (24) is not equal to (0)",
                   "thread 'test_ten' panicked at src/lib.rs:5:9:\nassertion `left == right` failed", "Expected: 0\n  Actual: 24", "FileNotFoundError: [Errno 2] No such file or directory: '24:00.txt'", "404 page not found", "Error: user 7 not found", "AssertionError: 24 is not a member of [0]",
                   "org.junit.ComparisonFailure: expected:<0> but was:<24>", "--- FAIL: TestMidnight (0.00s)\n    clock_test.go:9: got 24, want 0", "not finished after 300 seconds")
        for said in missing + a_fault:
            with self.subTest(said=said):
                self.assertEqual(bool(who_sees_it.MISSING.search(said)), said in missing)

    def test_red_because_a_new_file_is_gone_is_no_proof(self):
        """The new file may be the fix, or it may only be something the test reads."""
        for path, text, tests in (("data/midnight.txt", "1440", TESTS.replace("clock.hour(1440)", "clock.hour(int(open('data/midnight.txt').read()))")),
                                  ("midnight.py", "LATE = 1440\n", TESTS.replace("clock.hour(1440)", "clock.hour(__import__('midnight').LATE)"))):
            with self.subTest(path=path):
                self.start_again()
                self.comment_only(tests=tests, after=[(path, text)])
                code, said = self.prove()
                self.assertEqual(code, 2, said)
                self.assertIn("goes red only when %s is as it was before" % path, said)

    def test_something_an_earlier_run_left_behind(self):
        """The test is green only once, whatever the code is. The tool puts the fix back in and looks again."""
        self.comment_only(tests=TESTS.replace("        self.assertEqual(clock.hour(1440), 0)", "        open('ran-once', 'x').close()\n        self.assertEqual(clock.hour(1440), 0)"))
        code, said = self.prove()
        self.assertEqual(code, 2, said)
        self.assertIn("could not tell: tests/test_clock.py::Clock.test_midnight stays red when the fix is back in", said)

    def test_a_test_that_is_not_run_without_the_fix(self):
        """In some languages the code itself names the files with tests, so the old code leaves the new test out. Green then means nothing."""
        for what in ("running 0 tests", "ok"):
            with self.subTest(what=what):
                self.start_again()
                self.repo.write("run.py", LISTED % ("clock.py", what, 0))
                self.repo.write("clock.py", BUG + "# Clock.test_noon\n")
                self.base = self.repo.commit("a list in the code")
                self.fix(RED, STILL, code=FIX + "# Clock.test_noon Clock.test_midnight\n")
                code, said = self.check("--prove", sys.executable + " run.py {file} {name}")
                self.assertEqual(code, 2, said)
                self.assertIn("could not tell: tests/test_clock.py::Clock.test_midnight is not run at all without the change to clock.py", said)

    def test_a_command_that_runs_no_test(self):
        self.fix(RED, STILL)
        self.repo.write("run.py", LISTED % ("clock.py", "Ran 0 tests in 0.000s\n\nOK", 0))
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "--amend", "--no-edit")
        code, said = self.check("--prove", sys.executable + " run.py {file} {name}")
        self.assertEqual(code, 2, said)
        self.assertIn("could not tell: the command runs no test for tests/test_clock.py::Clock.test_midnight. It printed:\n      | Ran 0 tests", said)

    def test_what_test_programs_print_when_no_test_has_the_name(self):
        """Their exit code is 0. The last ones are what they print when all is well."""
        nothing = ("Ran 0 tests in 0.000s\n\nOK", "running 0 tests\n\ntest result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 3 filtered out", "testing: warning: no tests to run\nPASS\nok  clock 0.1s [no tests to run]",
                   "Tests:       2 skipped, 2 total\nSnapshots:   0 total", " Tests  1 skipped (1)", "  0 passing (1ms)", "0 runs, 0 assertions, 0 failures, 0 errors, 0 skips", "0 examples, 0 failures",
                   "No tests executed!", "No tests were found!!!", "Executed 0 tests, with 0 failures", "No test matches the given testcase filter", "Tests run: 0, Failures: 0",
                   "\u2714 clock.test.js (198.766958ms)\n\u2139 tests 1\n\u2139 suites 0\n\u2139 pass 1\n\u2139 fail 0", "\u2139 tests 0\n\u2139 suites 0\n\u2139 pass 0")
        fine = ("Ran 1 test in 0.000s\n\nOK", "running 1 test\ntest result: ok. 1 passed; 0 failed\n\n   Doc-tests clock\nrunning 0 tests\ntest result: ok. 0 passed; 0 failed", "ok  clock 0.1s", "Tests:       1 skipped, 1 passed, 2 total",
                " Tests  1 passed | 1 skipped (2)", "  1 passing (1ms)", "1 runs, 1 assertions, 0 failures, 0 errors, 0 skips", "1 example, 0 failures", "Executed 1 test, with 0 failures (0 unexpected)", "Tests run: 1, Failures: 0",
                "\u2714 ten (0.75ms)\n\u2139 tests 1\n\u2139 suites 0\n\u2139 pass 1\n\u2139 fail 0", "", "late: 0 tests are late")
        for said in nothing + fine:
            with self.subTest(said=said):
                self.assertEqual(who_sees_it.ran_nothing(said, "node --test --test-name-pattern {name} {file}"), said in nothing)
        self.assertFalse(who_sees_it.ran_nothing(nothing[-2], "node --test {file}"), "without a name in the command, the file is the test")

    def test_a_fix_in_a_file_with_data(self):
        self.repo.write("clock.py", FIX.replace("24", "int(open('hours.json').read())"))
        self.repo.write("hours.json", "25")
        self.base = self.repo.commit("a clock with settings")
        self.repo.write("hours.json", "24")
        self.fix(RED, STILL, code=FIX.replace("24", "int(open('hours.json').read())"))
        code, said = self.prove()
        self.assertEqual(code, 0, said)
        self.assertIn("goes red without the change to hours.json", said)

    def test_red_that_prints_nothing(self):
        """Nobody can see then whether it was the fault. The test may even have thrown the reason away."""
        self.repo.write("run.py", "import subprocess, sys\nsys.exit(subprocess.call([sys.executable, *sys.argv[1:]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))\n")
        self.base = self.repo.commit("a quiet runner")
        self.fix(RED, STILL)
        code, said = self.check("--prove", sys.executable + " run.py {file} {name}")
        self.assertEqual(code, 2, said)
        self.assertIn("could not tell: tests/test_clock.py::Clock.test_midnight goes red without the change to clock.py, but it prints nothing", said)

    def test_which_of_the_changed_files_made_the_difference(self):
        hours = "import a, b\ndef hour(minutes):\n    return minutes // 60 %% %s\n"
        for name, before, after, said_so in (
                ("only a comment in clock.py", {"clock.py": FIX, "visits.py": "LATE = 1500\n"}, {"clock.py": FIX + "# midnight\n", "visits.py": "LATE = 1440\n"}, "visits.py (the change to clock.py makes no difference to it), and"),
                ("a second file that was only tidied up", {"clock.py": BUG, "visits.py": "LATE  =  1440\n"}, {"clock.py": FIX, "visits.py": "LATE = 1440\n"}, "clock.py (the change to visits.py makes no difference to it), and"),
                ("each of two is enough", {"clock.py": hours % "max(a.N, b.N)", "a.py": "N = 99\n", "b.py": "N = 98\n"}, {"clock.py": hours % "max(a.N, b.N)", "a.py": "N = 24\n", "b.py": "N = 24\n"}, "a.py, b.py, and"),
                ("only both together", {"clock.py": hours % "min(a.N, b.N)", "a.py": "N = 99\n", "b.py": "N = 98\n"}, {"clock.py": hours % "min(a.N, b.N)", "a.py": "N = 24\n", "b.py": "N = 24\n"}, "a.py, b.py, and"),
                ("one cannot run without the other", {"clock.py": BUG, "a.py": "M = 1\n"}, {"clock.py": "from a import N\n" + FIX.replace("24", "N"), "a.py": "N = 24\n"}, "clock.py, and")):
            with self.subTest(name=name):
                self.start_again()
                for path, text in before.items():
                    self.repo.write(path, text)
                self.base = self.repo.commit("before")
                for path, text in after.items():
                    self.repo.write(path, text)
                self.fix(RED, STILL, code=after["clock.py"], tests=TESTS.replace("clock.hour(1440)", "clock.hour(__import__('visits').LATE)") if "visits.py" in after else TESTS)
                code, said = self.prove()
                self.assertEqual(code, 0, said)
                self.assertIn("goes red without the change to " + said_so, said)

    def test_a_package_in_a_folder_that_is_installed_in_place(self):
        self.repo.write("backend/src/clockpkg/__init__.py", "")
        self.repo.write("backend/src/clockpkg/hours.py", BUG)
        self.repo.write("backend/tests/test_clock.py", TESTS.replace("import clock", "import clockpkg.hours as clock").replace("sys.path.insert", "0 and sys.path.insert").replace("    def test_midnight", "    def not_yet"))
        self.base = self.repo.commit("a backend")
        site = os.path.join(self.repo.dir, "..", os.path.basename(self.repo.dir) + "-site")
        os.makedirs(site)
        self.addCleanup(shutil.rmtree, site)
        with open(os.path.join(site, "sitecustomize.py"), "w") as f:
            f.write("import sys\nsys.path.append(%r)\n" % os.path.join(self.repo.dir, "backend/src"))
        os.environ["PYTHONPATH"] = site
        self.addCleanup(os.environ.pop, "PYTHONPATH")
        self.repo.write("backend/src/clockpkg/hours.py", FIX)
        self.repo.write("backend/tests/test_clock.py", TESTS.replace("import clock", "import clockpkg.hours as clock").replace("sys.path.insert", "0 and sys.path.insert"))
        self.repo.commit("fix: midnight\n\n" + RED.replace("tests/", "backend/tests/") + "\n" + STILL.replace("tests/", "backend/tests/"))
        code, said = self.prove()
        self.assertEqual(code, 0, said)

    def test_old_code_that_cannot_run_beside_the_new_files(self):
        self.repo.write("clock.py", FIX.replace("24", "int(open('hours.json').read())"))
        self.repo.write("hours.json", "25")
        self.base = self.repo.commit("a clock with settings")
        self.repo.write("hours.json", '{"hours": 24}')
        self.fix(RED, STILL, code="import json\n" + FIX.replace("24", "json.load(open('hours.json'))['hours']"))
        code, said = self.prove()
        self.assertEqual(code, 2, said)
        self.assertIn("could not tell: tests/test_clock.py::Clock.test_noon goes red too when only clock.py is as it was before", said)

    def test_new_files_beside_a_real_fix(self):
        self.repo.write("hours.py", "HOURS = 24\n")
        self.fix(RED, STILL, code="from hours import HOURS\ndef hour(minutes):\n    return minutes // 60 % HOURS\n")
        code, said = self.prove()
        self.assertEqual(code, 0, said)
        self.assertIn("goes red without the change to clock.py", said)

    def test_what_a_fault_may_look_like(self):
        """"24 not found in [0]" is a fault, and so is None where a number should be. Nothing new is missing there."""
        for code, tests in ((BUG, TESTS.replace("assertEqual(clock.hour(1440), 0)", "assertIn(clock.hour(1440), [0])")),
                            ("def hour(minutes):\n    return None if minutes == 1440 else minutes // 60\n", TESTS.replace("clock.hour(1440), 0", "clock.hour(1440).bit_length(), 0"))):
            with self.subTest(code=code):
                self.start_again()
                self.repo.write("clock.py", "# a clock\n" + code)
                self.base = self.repo.commit("a clock")
                self.fix(RED, STILL, tests=tests)
                exit_code, said = self.prove()
                self.assertEqual(exit_code, 0, said)

    def test_a_build_that_looks_at_whole_seconds(self):
        """As make does on a Mac: it builds again only when the source is newer by a second."""
        self.repo.write("build.py", "import os, shutil, sys, unittest\nif not os.path.exists('out/clock.py') or int(os.path.getmtime('clock.py')) > int(os.path.getmtime('out/clock.py')):\n"
                                    "    os.makedirs('out', exist_ok=True); shutil.copyfile('clock.py', 'out/clock.py')\nsys.path.insert(0, 'out')\nimport clock\nprint(clock.hour(1440))\n"
                                    "sys.exit(clock.hour(1440) != 0 if 'midnight' in sys.argv[1] else clock.hour(720) != 12)\n")
        self.base = self.repo.commit("a build")
        self.fix(RED, STILL)
        for turn in range(2):
            code, said = self.check("--prove", sys.executable + " build.py {name}")
            self.assertEqual(code, 0, said)

    def test_a_build_that_overlooks_the_change(self):
        """A Makefile may not know that the test needs clock.h. Then the old code is never built, and green says nothing."""
        self.repo.write("build.py", "import os, shutil, sys\nout, test = 'out/clock.py', sys.argv[1]\nif not os.path.exists(out) or os.path.getmtime(test) > os.path.getmtime(out):\n"
                                    "    compile(open(test).read(), test, 'exec'); compile(open('clock.py').read(), 'clock.py', 'exec')\n"
                                    "    os.makedirs('out', exist_ok=True); shutil.copyfile('clock.py', out)\nsys.path.insert(0, 'out')\nimport clock\n"
                                    "sys.exit(clock.hour(1440) != 0 if 'midnight' in sys.argv[2] else clock.hour(720) != 12)\n")
        self.base = self.repo.commit("a build")
        self.fix(RED, STILL)
        code, said = self.check("--prove", sys.executable + " build.py {file} {name}")
        self.assertEqual(code, 2, said)
        self.assertIn("could not tell: tests/test_clock.py::Clock.test_midnight stays green without the fix, but it does not read the changed files", said)

    def test_the_line_that_says_why_is_shown(self):
        """Many test programs end with a page of numbers."""
        noise = "\nimport atexit\natexit.register(lambda: print('\\n'.join('number %d' % n for n in range(30))))\n"
        self.fix(RED, STILL, code=FIX + "\ndef at(minutes):\n    return hour(minutes)\n", tests=noise + TESTS.replace("clock.hour(1440)", "clock.at(1440)"))
        self.assertIn("      | AttributeError: module 'clock' has no attribute 'at'", self.prove()[1])
        self.fix(RED, STILL, tests=noise + TESTS.replace("1440), 0", "1440), 7"))
        said = self.prove()[1]
        self.assertIn("      | AssertionError: 0 != 7\n", said)
        self.assertIn("      | number 29\n", said)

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
        self.repo.write("src/oneclock.py", BUG)
        self.base = self.repo.commit("a package and a single file")
        site = os.path.join(self.repo.dir, "..", os.path.basename(self.repo.dir) + "-site")
        os.makedirs(site)
        self.addCleanup(shutil.rmtree, site)
        with open(os.path.join(site, "sitecustomize.py"), "w") as f:
            f.write("import sys\nsys.path.append(%r)\n" % os.path.join(self.repo.dir, "src"))
        os.environ["PYTHONPATH"] = site
        self.addCleanup(os.environ.pop, "PYTHONPATH")
        for path, name in (("src/clockpkg/__init__.py", "clockpkg"), ("src/oneclock.py", "oneclock")):
            with self.subTest(path=path):
                self.repo.git("reset", "-q", "--hard", self.base)
                self.repo.write(path, FIX)
                self.repo.write("tests/test_clock.py", TESTS.replace("import clock", "import %s as clock" % name))
                self.repo.commit("fix: midnight\n\n" + RED + "\n" + STILL)
                code, said = self.prove()
                self.assertEqual(code, 0, said)

    def test_code_in_a_folder_named_checks(self):
        """A file named check_clock.py may be a test. A folder named checks mostly is not."""
        self.repo.write("checks/clock.py", BUG)
        self.base = self.repo.commit("a check")
        self.repo.write("checks/clock.py", FIX)
        self.repo.write("tests/test_clock.py", TESTS.replace("import clock", "from checks import clock"))
        self.repo.commit("fix: midnight\n\n" + RED + "\n" + STILL)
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
        """They stand beside the code or in any folder above it, with a package.json or without."""
        self.repo.write(".gitignore", "node_modules/\n")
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
        self.assertEqual(code, 2)
        self.assertIn("could not tell: tests/test_clock.py::Clock.test_midnight goes red without the change to clock.py, but perhaps only because something new is missing there", said)
        self.assertIn("      | AttributeError: module 'clock' has no attribute 'at'", said)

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
        self.assertEqual(code, 2)
        self.assertIn("could not tell: it changes nothing but tests, so there is no fix to take out", said)

    def test_nothing_goes_on_after_a_test_that_never_ends(self):
        """The test may have started other programs, as npx and make do. Without the fix one of them may run forever."""
        self.repo.write("run.py", "import subprocess, sys\nsys.exit(subprocess.call([sys.executable, *sys.argv[1:]]))\n")
        self.repo.write("clock.py", "import os\ndef hour(minutes):\n    if minutes >= 1440:\n        open(%r, 'w').write(str(os.getpid()))\n    while minutes >= 1440:\n        pass\n    return minutes // 60\n" % (self.repo.dir + "/.git/pid"))
        self.base = self.repo.commit("a clock that hangs")
        self.fix(RED, STILL)
        code, said = self.check("--seconds", "3", "--prove", sys.executable + " run.py {file} {name}")
        self.assertEqual(code, 0, said)
        with open(self.repo.dir + "/.git/pid") as f:
            process = int(f.read())
        try:
            os.kill(process, signal.SIGKILL)
        except ProcessLookupError:
            return                                             # seen: a test that finds it still running fails in the next line
        self.fail("the test still ran after the tool had ended")

    def test_a_link_is_broken_and_not_what_it_points_to(self):
        outside = os.path.join(self.repo.dir, ".git", "yours.py")
        with open(outside, "w") as f:
            f.write("yours")
        self.fix(RED, STILL, code=BUG)
        os.symlink(outside, os.path.join(self.repo.dir, "zone.py"))
        self.base = self.repo.commit("a link")
        os.remove(os.path.join(self.repo.dir, "zone.py"))
        os.symlink("nowhere", os.path.join(self.repo.dir, "zone.py"))
        self.fix(RED, STILL, tests=TESTS.replace("1440), 0", "1440), 24"), code=BUG)
        self.assertEqual(self.prove()[0], 2)
        with open(outside) as f:
            self.assertEqual(f.read(), "yours")

    def test_no_hook_runs_in_the_copy(self):
        """A hook that installs libraries after a checkout would do it through the link, in your own folder."""
        hook = os.path.join(self.repo.dir, ".git", "hooks", "post-checkout")
        os.makedirs(os.path.dirname(hook), exist_ok=True)
        with open(hook, "w") as f:
            f.write("#!/bin/sh\ntouch '%s/.git/hook-ran'\n" % self.repo.dir)
        os.chmod(hook, 0o755)
        self.fix(RED, STILL)
        self.assertEqual(self.prove()[0], 0)
        self.assertFalse(os.path.exists(os.path.join(self.repo.dir, ".git", "hook-ran")))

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
