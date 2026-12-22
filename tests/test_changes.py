"""Only what a change adds is asked about, and what the command prints and returns."""
import unittest

from context import Repo
import who_sees_it as tool

SILENT = "def %s():\n    try:\n        work()\n    except Exception:\n        pass\n"


class OnlyWhatIsNew(unittest.TestCase):
    def setUp(self):
        self.repo = Repo(self)
        self.repo.write("old.py", SILENT % "old")
        self.base = self.repo.commit()

    def found(self, base=None, tip="HEAD", **options):
        return [(f.path, f.handler.line) for f in tool.changes(self.repo.dir, base or self.base, tip, **options).found]

    def test_a_new_handler(self):
        self.repo.write("new.py", SILENT % "new")
        self.repo.commit()
        self.assertEqual(self.found(), [("new.py", 4)])

    def test_an_old_handler_beside_a_new_line_is_left_alone(self):
        self.repo.write("old.py", SILENT % "old" + "\nLIMIT = 3\n")
        self.repo.commit()
        self.assertEqual(self.found(), [])

    def test_an_old_handler_that_was_changed_is_asked_about(self):
        self.repo.write("old.py", (SILENT % "old").replace("pass", "return None"))
        self.repo.commit()
        self.assertEqual(self.found(), [("old.py", 4)])

    def test_what_others_did_on_the_main_branch_is_not_this_change(self):
        self.repo.git("checkout", "-q", "-b", "mine")
        self.repo.write("mine.py", SILENT % "mine")
        self.repo.commit()
        self.repo.git("checkout", "-q", "main")
        self.repo.write("theirs.py", SILENT % "theirs")
        self.repo.commit()
        self.assertEqual(self.found("main", "mine"), [("mine.py", 4)])

    def test_javascript_and_typescript(self):
        for path in ("a.js", "b.jsx", "c.ts", "d.tsx", "e.mjs", "f.cjs"):
            self.repo.write(path, "load().catch(() => {});\n")
        self.repo.write("g.go", "// catch (e) {}\n")
        self.repo.commit()
        self.assertEqual(self.found(), [(p, 1) for p in ("a.js", "b.jsx", "c.ts", "d.tsx", "e.mjs", "f.cjs")])

    def test_tests_are_left_out_unless_asked_for(self):
        paths = ["conftest.py", "src/__tests__/a.py", "src/a.test.ts", "src/b_test.py", "src/c.spec.js", "tests/a.py", "x/test_d.py"]
        for path in paths:
            self.repo.write(path, SILENT % "x" if path.endswith(".py") else "load().catch(() => {});\n")
        self.repo.write("src/latest.py", SILENT % "x")
        self.repo.commit()
        self.assertEqual(self.found(), [("src/latest.py", 4)])
        self.assertEqual(sorted(p for p, _ in self.found(tests=True)), sorted(paths + ["src/latest.py"]))

    def test_a_moved_file_is_not_new(self):
        self.repo.git("mv", "old.py", "moved.py")
        self.repo.commit()
        self.assertEqual(self.found(), [])

    def test_a_moved_file_is_not_new_whatever_the_settings(self):
        self.repo.git("config", "diff.renames", "false")
        self.repo.git("mv", "old.py", "moved.py")
        self.repo.commit()
        self.assertEqual(self.found(), [])

    def test_other_peoples_code_is_not_read(self):
        for path in ("static/vendor/jquery/jquery.js", "third_party/a.py", "web/node_modules/b/c.js", "dist/d.js", "vendors/e.ts"):
            self.repo.write(path, SILENT % "x" if path.endswith(".py") else "load().catch(() => {});\n")
        self.repo.commit()
        self.assertEqual(self.found(), [])

    def test_a_packed_script_is_not_read(self):
        self.repo.write("page.min.js", "load().catch(()=>{});\n")
        self.repo.commit()
        self.assertEqual(self.found(), [])

    def test_a_name_with_a_space_and_an_accent(self):
        self.repo.write("my café.py", SILENT % "x")
        self.repo.commit()
        self.assertEqual(self.found(), [("my café.py", 4)])

    def test_somebodys_own_diff_settings_change_nothing(self):
        self.repo.git("config", "diff.noprefix", "true")
        self.repo.git("config", "color.ui", "always")
        self.repo.write("new.py", SILENT % "new")
        self.repo.commit()
        self.assertEqual(self.found(), [("new.py", 4)])

    def test_a_line_that_looks_like_a_part_of_the_diff(self):
        middle = "".join("A%d = 1\n" % i for i in range(9))
        self.repo.write("a.py", middle)
        base = self.repo.commit()
        self.repo.write("a.py", 'TEXT = """\n++ b/b.py\n"""\n' + middle + SILENT % "a")
        self.repo.commit()
        self.assertEqual(self.found(base), [("a.py", 16)])

    def test_a_file_it_cannot_read_is_named_never_passed_over(self):
        self.repo.write("broken.py", "def f(:\n")
        self.repo.commit()
        self.assertEqual(tool.changes(self.repo.dir, self.base, "HEAD").unread, ["broken.py"])


class TheCommand(unittest.TestCase):
    def setUp(self):
        self.repo = Repo(self)
        self.repo.write("a.py", "A = 1\n")
        self.base = self.repo.commit()

    def test_it_names_the_place_and_what_happens_there(self):
        self.repo.write("app/sync.py", SILENT % "sync")
        self.repo.commit()
        code, said = self.repo.tool("catches", self.base)
        self.assertEqual(code, 1)
        self.assertIn("app/sync.py:4  except Exception:  (does nothing)", said)
        self.assertIn("1 new error handler nobody would see", said)

    def test_a_reason_is_shown_to_whoever_reads_the_change(self):
        self.repo.write("app/hint.py", (SILENT % "hint").replace("pass", "pass  # quiet: only the hint is missing"))
        self.repo.commit()
        code, said = self.repo.tool("catches", self.base)
        self.assertEqual(code, 0)
        self.assertIn("app/hint.py:4  quiet: only the hint is missing", said)

    def test_any_comment_as_a_reason(self):
        self.repo.write("app/hint.py", (SILENT % "hint").replace("pass", "pass  # the file may be gone by now"))
        self.repo.commit()
        self.assertEqual(self.repo.tool("catches", self.base)[0], 1)
        code, said = self.repo.tool("catches", self.base, "--comments")
        self.assertEqual(code, 0)
        self.assertIn('app/hint.py:4  "the file may be gone by now"', said)

    def test_of_a_long_reason_the_end_is_shown(self):
        """The handler's own comment comes last, after the ones above the try."""
        self.repo.write("app/hint.py", "# %s\ntry:\n    work()\nexcept Exception:\n    pass  # the file may be gone by now\n" % ("what this is about " * 20))
        self.repo.commit()
        code, said = self.repo.tool("catches", self.base, "--comments")
        line = next(l for l in said.split("\n") if l.startswith("app/hint.py"))
        self.assertLess(len(line), 230)
        self.assertTrue(line.endswith('the file may be gone by now"'), line)

    def test_no_commit_at_all(self):
        code, said = self.repo.tool("catches", "main")
        self.assertEqual((code, said), (2, "who-sees-it: nothing to look at, there is no commit between main and HEAD\n"))

    def test_changes_that_are_not_committed_yet(self):
        self.repo.write("app/sync.py", SILENT % "sync")
        self.repo.write("a.py", "A = 2\n")
        self.repo.write("notes.txt", "not code\n")
        code, said = self.repo.tool("catches", "main")
        self.assertEqual(code, 2)
        self.assertIn("2 changed files are not committed yet and were not read: a.py, app/sync.py", said)
        self.repo.git("add", "a.py")
        self.repo.git("commit", "-q", "-m", "half of it")
        code, said = self.repo.tool("catches", self.base)
        self.assertEqual(code, 2)
        self.assertIn("1 changed file is not committed yet and was not read: app/sync.py", said)

    def test_no_code_was_changed(self):
        self.repo.write("notes.txt", "not code\n")
        self.repo.commit()
        code, said = self.repo.tool("catches", self.base)
        self.assertEqual((code, said), (0, "who-sees-it: nothing to read, this change has no Python, JavaScript or TypeScript file outside the tests\n"))

    def test_from_a_folder_inside_the_project(self):
        self.repo.write("app/sync.py", SILENT % "sync")
        self.repo.write("web/a.js", "ok();\n")
        self.repo.commit()
        self.assertIn("app/sync.py:4", self.repo.tool("catches", self.base, folder="web")[1])

    def test_outside_a_git_project(self):
        import tempfile
        with tempfile.TemporaryDirectory() as outside:
            code, said = self.repo.tool("catches", "main", folder=outside)
        self.assertEqual((code, said), (2, "who-sees-it: this folder is not in a git project\n"))

    def test_nothing_new(self):
        self.repo.write("a.py", "A = 2\n")
        self.repo.commit()
        code, said = self.repo.tool("catches", self.base)
        self.assertEqual((code, said), (0, "who-sees-it: no new error handler hides its failure (1 file read)\n"))

    def test_an_unread_file_is_not_a_pass(self):
        self.repo.write("broken.py", "def f(:\n")
        self.repo.commit()
        code, said = self.repo.tool("catches", self.base)
        self.assertEqual(code, 2)
        self.assertIn("could not read broken.py", said)

    def test_a_wrong_name_for_the_base(self):
        code, said = self.repo.tool("catches", "no-such-branch")
        self.assertEqual(code, 2)
        self.assertIn("no-such-branch", said)
        self.assertNotIn("Traceback", said)


if __name__ == "__main__":
    unittest.main()
