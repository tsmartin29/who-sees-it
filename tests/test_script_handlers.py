"""Which new JavaScript and TypeScript error handlers hide a failure, and which do not."""
import unittest

import context  # noqa: F401  (puts the tool on the path)
import who_sees_it as tool


def why(text, **options):
    return [h.why for h in tool.script_handlers(text, **options) if not h.reason]


def catch(body, head="catch (e)"):
    return "async function load() {\n  try {\n    await work();\n  } %s {%s}\n}\n" % (head, body)


class HidesTheFailure(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(why(catch("")), ["does nothing"])
        self.assertEqual(why(catch("", "catch")), ["does nothing"])
        self.assertEqual(why(catch("", "catch (e: unknown)")), ["does nothing"])

    def test_a_comment_does_not_make_it_visible(self):
        self.assertEqual(why(catch(" /* ignore */ ")), ["does nothing"])
        self.assertEqual(why(catch("\n    // ignore\n  ")), ["does nothing"])

    def test_returning_nothing(self):
        for value in ("null", "undefined", "false", "true", "0", "-1", "''", '""', "[]", "{}"):
            with self.subTest(value=value):
                self.assertEqual(why(catch(" return %s; " % value)), ["returns " + value])

    def test_a_bare_return(self):
        self.assertEqual(why(catch(" return; ")), ["returns undefined"])

    def test_leaving_the_loop(self):
        self.assertEqual(why(catch(" continue; ")), ["skips to the next one"])
        self.assertEqual(why(catch(" break; ")), ["stops the loop"])

    def test_a_name_set_to_nothing(self):
        self.assertEqual(why(catch(" rows = []; ")), ["sets rows to []"])

    def test_a_log_line_is_not_seen(self):
        for level, line in (("log", "a log line"), ("debug", "a debug line"), ("info", "an info line")):
            with self.subTest(level=level):
                self.assertEqual(why(catch(" console.%s('no answer', e.message); " % level)), ["writes " + line])

    def test_two_quiet_steps(self):
        self.assertEqual(why(catch("\n    console.log(e)\n    return null\n  ")), ["writes a log line, returns null"])


class APromiseThatDropsItsError(unittest.TestCase):
    def test_arrow_functions(self):
        for given, said in (("() => {}", "does nothing"), ("() => null", "returns null"), ("(e) => undefined", "returns undefined"),
                            ("e => []", "returns []"), ("() => ({})", "returns {}"), ("e => { return false; }", "returns false"),
                            ("(e: Error): void => {}", "does nothing"), ("async () => {}", "does nothing"),
                            ("e => console.log(e)", "writes a log line")):
            with self.subTest(given=given):
                self.assertEqual(why("load().catch(%s);\n" % given), [said])

    def test_old_functions(self):
        self.assertEqual(why("load().catch(function (e) {});\n"), ["does nothing"])

    def test_noop(self):
        self.assertEqual(why("load().catch(noop);\n"), ["does nothing"])
        self.assertEqual(why("load().catch(_.noop);\n"), ["does nothing"])

    def test_over_several_lines(self):
        self.assertEqual(why("load()\n  .then(show)\n  .catch(() => {\n    // ignore\n  });\n"), ["does nothing"])


class SomebodySeesIt(unittest.TestCase):
    def test_in_a_catch(self):
        for body in ("throw e;", "setError(e);", "this.failed = true;", "return fallback;", "return 'not loaded';", "return e;",
                     "console.warn(e); return null;", "console.error(e);", "reject(e);", "if (gone(e)) return null; throw e;"):
            with self.subTest(body=body):
                self.assertEqual(why(catch(" %s " % body)), [])

    def test_in_a_promise(self):
        for given in ("showError", "reject", "e => showError(e)", "(e) => { throw e; }", "e => console.error(e)", "() => fallback"):
            with self.subTest(given=given):
                self.assertEqual(why("load().catch(%s);\n" % given), [])

    def test_strict_counts_no_log_line_as_seen(self):
        self.assertEqual(why(catch(" console.error(e); "), strict=True), ["writes an error line"])


class NothingToTell(unittest.TestCase):
    def test_reading_something_that_may_be_wrong(self):
        """In JavaScript a catch cannot say which error it expects. When all it surrounds is reading a text, that says it."""
        for text in ("try { return new URL(u).protocol === 'https:'; } catch { return false; }", "try { return JSON.parse(t.trim()); } catch (e) { return {}; }",
                     "try { new RegExp(p); } catch { ok = false; }"):
            with self.subTest(text=text):
                self.assertEqual(why(text + "\n"), [])
        self.assertEqual(why("try { save(JSON.parse(t)); } catch (e) {}\n"), ["does nothing"])
        self.assertEqual(why("try { t.trim(); } catch (e) {}\n"), ["does nothing"])
        self.assertEqual(why("JSON.parse(t); } catch (e) {}\n"), ["does nothing"])      # half a file: no try to look into
        self.assertEqual(why("try { return JSON.parse(t); } catch (e) { return {}; }\n", strict=True), ["returns {}"])

    def test_cleaning_up(self):
        for text in ("try { socket.close(); } catch {}", "try { a.disconnect(); b.stop(); } catch (e) {}", "await reader.cancel().catch(() => {});", "conn.close(1000, 'bye').catch(noop);"):
            with self.subTest(text=text):
                self.assertEqual(why(text + "\n"), [])
        self.assertEqual(why("try { socket.send(b); socket.close(); } catch {}\n"), ["does nothing"])


class NotAHandlerAtAll(unittest.TestCase):
    def test_in_a_comment_or_a_string(self):
        for text in ("// try {} catch (e) {}\n", "/* catch (e) {} */\n", "const s = 'catch (e) {}';\n", "const s = `catch (e) {}`;\n",
                     "const r = /catch (e) {}/;\n"):
            with self.subTest(text=text):
                self.assertEqual(why(text), [])

    def test_braces_in_strings_do_not_end_the_handler(self):
        self.assertEqual(why(catch(" show('}'); ")), [])
        self.assertEqual(why(catch(" show(`}${e}`); ")), [])
        self.assertEqual(why(catch(" show(/[}]/); ")), [])

    def test_an_apostrophe_in_page_text(self):
        self.assertEqual(why("const a = <p>Don't</p>;\n" + catch("")), ["does nothing"])

    def test_code_inside_a_template_is_read(self):
        self.assertEqual(why("const s = `${items.map(i => { try { return f(i); } catch { return null; } })}`;\n"), ["returns null"])

    def test_a_division_is_not_a_pattern(self):
        self.assertEqual(why("const x = a / b; load().catch(() => {}); const y = c / d;\n"), ["does nothing"])

    def test_code_after_a_template_is_read(self):
        self.assertEqual(why("const s = `${a}b`; load().catch(() => {});\n"), ["does nothing"])
        self.assertEqual(why("const s = `${f({ a: `${b}` })}`; load().catch(() => {}); const t = `c`;\n"), ["does nothing"])

    def test_a_function_with_catch_in_its_name(self):
        self.assertEqual(why("const net = { dogcatch (e) {} };\n"), [])


class AReason(unittest.TestCase):
    def reasons(self, text):
        return [h.reason for h in tool.script_handlers(text)]

    def test_inside(self):
        self.assertEqual(self.reasons(catch(" /* quiet: only the hint is missing */ ")), ["quiet: only the hint is missing"])

    def test_on_the_line_above(self):
        self.assertEqual(self.reasons("// seen: the page keeps its 'loading' line\nload().catch(() => {});\n"),
                         ["seen: the page keeps its 'loading' line"])

    def test_at_the_end_of_the_line(self):
        self.assertEqual(self.reasons("load().catch(() => {}); // quiet: tried again in a minute\n"),
                         ["quiet: tried again in a minute"])

    def test_one_word_is_not_a_reason(self):
        self.assertEqual(self.reasons(catch(" /* quiet: ok */ ")), [None])


    def test_any_comment_when_that_is_asked_for(self):
        for text in ("try { a() } catch (e) { /* the file may be gone by now */ }\n", "try {\n  a()\n} catch (e) {\n  // the file may be\n  // gone by now\n}\n"):
            with self.subTest(text=text):
                self.assertEqual([h.reason for h in tool.script_handlers(text, comments=True)], ['"the file may be gone by now"'])
        self.assertEqual([h.reason for h in tool.script_handlers("try { a() } catch (e) { /* eslint-disable-line no-empty -- it is fine */ }\n", comments=True)], [None])


class WhereItLooks(unittest.TestCase):
    TWO = catch("\n    // ignore\n  ") + "load().catch(() => {});\n"        # handlers on lines 4 and 8

    def test_line_numbers(self):
        self.assertEqual([h.line for h in tool.script_handlers(self.TWO)], [4, 8])

    def test_the_head_is_the_handler_and_not_what_stands_before_it(self):
        self.assertEqual([h.head for h in tool.script_handlers("if (field(at) && host.contains(at)) try { go(at) } catch (e) { /* no */ }\nload(1, 2, 3).catch(() => {\n});\n")],
                         ["catch (e) { }", ".catch(() => {"])

    def test_only_handlers_with_a_new_line(self):
        self.assertEqual([h.line for h in tool.script_handlers(self.TWO, new={5})], [4])
        self.assertEqual([h.line for h in tool.script_handlers(self.TWO, new={3})], [])


if __name__ == "__main__":
    unittest.main()
