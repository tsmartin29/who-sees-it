"""Which new Python error handlers hide a failure, and which do not."""
import textwrap
import unittest

import context  # noqa: F401  (puts the tool on the path)
import who_sees_it as tool


def handler(body, clause="except Exception:"):
    """A small function whose error handler has this clause and this body."""
    body = textwrap.indent(textwrap.dedent(body).strip("\n"), " " * 8)
    return "def load():\n    try:\n        work()\n    %s\n%s\n" % (clause, body)


def why(text, **options):
    """The verdicts for handlers nobody explained, in the order of the file."""
    return [h.why for h in tool.python_handlers(text, **options) if not h.reason]


class HidesTheFailure(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(why(handler("pass")), ["does nothing"])

    def test_an_ellipsis_is_a_pass(self):
        self.assertEqual(why(handler("...")), ["does nothing"])

    def test_continue(self):
        text = "for x in xs:\n    try:\n        work(x)\n    except Exception:\n        continue\n"
        self.assertEqual(why(text), ["skips to the next one"])

    def test_returning_nothing(self):
        for value in ("None", "False", "True", "0", "''", "[]", "{}", "()", "dict()", "set()"):
            with self.subTest(value=value):
                self.assertEqual(why(handler("return " + value)), ["returns " + value])

    def test_returning_nothing_twice(self):
        self.assertEqual(why(handler("return None, []")), ["returns (None, [])"])

    def test_minus_one(self):
        self.assertEqual(why(handler("return -1")), ["returns -1"])

    def test_a_bare_return(self):
        self.assertEqual(why(handler("return")), ["returns None"])

    def test_a_local_name_set_to_nothing(self):
        self.assertEqual(why(handler("rows = []")), ["sets rows to []"])

    def test_a_debug_line_is_not_seen(self):
        self.assertEqual(why(handler("log.debug('no answer')")), ["writes a debug line"])
        self.assertEqual(why(handler("logging.info('no answer')")), ["writes an info line"])

    def test_two_quiet_steps(self):
        self.assertEqual(why(handler("log.debug('no answer')\nreturn []")),
                         ["writes a debug line, returns []"])

    def test_an_if_whose_every_branch_is_quiet(self):
        self.assertEqual(why(handler("if verbose:\n    log.debug('x')\nreturn None")),
                         ["writes a debug line, returns None"])

    def test_bare_except(self):
        self.assertEqual(why(handler("pass", "except:")), ["does nothing"])

    def test_one_wide_name_among_narrow_ones(self):
        self.assertEqual(why(handler("pass", "except (KeyError, OSError):")), ["does nothing"])

    def test_suppress_is_the_same_thing_with_a_nicer_name(self):
        for call in ("suppress(Exception)", "contextlib.suppress(OSError)", "suppress(KeyError, OSError)"):
            with self.subTest(call=call):
                self.assertEqual(why("with %s:\n    work()\n" % call), ["suppress() drops it"])


class SomebodySeesIt(unittest.TestCase):
    def test_it_is_raised_again(self):
        self.assertEqual(why(handler("raise")), [])
        self.assertEqual(why(handler("raise RuntimeError('no list') from None")), [])

    def test_a_warning_or_worse_is_seen(self):
        for level in ("warning", "warn", "error", "exception", "critical"):
            with self.subTest(level=level):
                self.assertEqual(why(handler("log.%s('no answer')\nreturn None" % level)), [])

    def test_print_is_how_a_command_line_tool_speaks(self):
        self.assertEqual(why(handler("print('could not read the list')\nreturn 1")), [])

    def test_a_mark_on_an_object_may_be_shown_somewhere(self):
        self.assertEqual(why(handler("self.failed = True")), [])
        self.assertEqual(why(handler("self.rows = []")), [])

    def test_any_other_call_may_tell_somebody(self):
        self.assertEqual(why(handler("tell(error)")), [])

    def test_info_that_is_not_a_log(self):
        """Web frameworks show the user a line with a call that looks like logging."""
        self.assertEqual(why(handler("messages.info(request, 'Not saved. Try again.')")), [])

    def test_a_filled_list_or_dict_goes_back_to_the_caller(self):
        for value in ("dict(error=1)", "{'error': 1}", "[error]", "(None, error)", "list(rows)"):
            with self.subTest(value=value):
                self.assertEqual(why(handler("return " + value)), [])

    def test_the_other_branch_tells_somebody(self):
        self.assertEqual(why(handler("if verbose:\n    pass\nelse:\n    tell(error)")), [])

    def test_words_or_a_name_that_go_back_to_the_caller(self):
        self.assertEqual(why(handler("return 'could not read the list'")), [])
        self.assertEqual(why(handler("return fallback")), [])


    def test_the_next_step_raises(self):
        text = "def check(x):\n    try:\n        return one(x)\n    except OSError:\n        pass\n    %s\n"
        self.assertEqual(why(text % "raise Refused(x)"), [])
        self.assertEqual(why(text % "return two(x)"), ["does nothing"])

    def test_the_next_step_is_only_looked_at_when_the_handler_goes_on_to_it(self):
        self.assertEqual(why("try:\n    one()\nexcept OSError:\n    return None\nraise Refused()\n"), ["returns None"])


class CleaningUp(unittest.TestCase):
    """What was to be closed or deleted may be gone already."""

    def test_only_cleaning_up(self):
        for step in ("sock.close()", "os.unlink(path)", "path.parent.rmdir()", "await writer.wait_closed()", "a.cancel()\n        b.stop()"):
            with self.subTest(step=step):
                self.assertEqual(why("async def f():\n    try:\n        %s\n    except OSError:\n        pass\n" % step), [])
        self.assertEqual(why("with suppress(Exception):\n    sock.close()\n"), [])

    def test_cleaning_up_and_something_else(self):
        self.assertEqual(why("try:\n    sock.send(b)\n    sock.close()\nexcept OSError:\n    pass\n"), ["does nothing"])
        self.assertEqual(why("with suppress(Exception):\n    done = sock.close()\n"), ["suppress() drops it"])

    def test_strict_asks_all_the_same(self):
        self.assertEqual(why("with suppress(Exception):\n    sock.close()\n", strict=True), ["suppress() drops it"])


class TheNameOfTheErrorIsTheReason(unittest.TestCase):
    """`except KeyError: return None` says itself what was expected. Such narrow ones are only asked about with --strict."""

    def test_narrow_names_are_left_alone(self):
        for clause in ("except KeyError:", "except (ValueError, IndexError):", "except ImportError as e:",
                       "except queue.Empty:", "except json.JSONDecodeError:", "except asyncio.CancelledError:", "except User.DoesNotExist:",
                       "except errors.PageNotFoundError:"):
            with self.subTest(clause=clause):
                self.assertEqual(why(handler("pass", clause)), [])

    def test_a_change_inside_a_with_is_not_a_new_suppress(self):
        text = "with suppress(OSError):\n    one()\n    two()\n"
        self.assertEqual([h.line for h in tool.python_handlers(text, new={3})], [])
        self.assertEqual([h.line for h in tool.python_handlers(text, new={1})], [1])

    def test_suppress_with_a_narrow_name(self):
        self.assertEqual(why("with suppress(FileNotFoundError):\n    work()\n"), [])

    def test_strict_asks_about_them_too(self):
        self.assertEqual(why(handler("pass", "except KeyError:"), strict=True), ["does nothing"])

    def test_strict_counts_no_log_line_as_seen(self):
        self.assertEqual(why(handler("log.error('no answer')"), strict=True), ["writes an error line"])
        self.assertEqual(why(handler("print('no answer')"), strict=True), ["prints a line"])


class AReason(unittest.TestCase):
    def reasons(self, text):
        return [h.reason for h in tool.python_handlers(text)]

    def test_on_the_line_of_the_handler(self):
        text = handler("pass", "except Exception:  # quiet: only the hint is missing")
        self.assertEqual(self.reasons(text), ["quiet: only the hint is missing"])

    def test_inside_the_handler(self):
        text = handler("# seen: the status page says 'list not loaded'\nreturn []")
        self.assertEqual(self.reasons(text), ["seen: the status page says 'list not loaded'"])

    def test_on_the_line_above(self):
        text = "try:\n    work()\n# quiet: a second try follows in a minute\nexcept Exception:\n    pass\n"
        self.assertEqual(self.reasons(text), ["quiet: a second try follows in a minute"])

    def test_under_the_last_step(self):
        text = handler("pass\n# quiet: only the hint is missing") + "\n# quiet: this one belongs to nobody\n"
        self.assertEqual(self.reasons(text), ["quiet: only the hint is missing"])

    def test_a_comment_after_the_handler_is_not_its_reason(self):
        self.assertEqual(self.reasons(handler("pass") + "    # quiet: this is about the next step\n    more()\n"), [None])

    def test_a_comment_at_the_end_of_the_line_above_belongs_to_that_line(self):
        text = "try:\n    work()  # quiet: this is about the work\nexcept Exception:\n    pass\n"
        self.assertEqual(self.reasons(text), [None])

    def test_with_a_capital(self):
        self.assertEqual(self.reasons(handler("pass  # Quiet: only the hint is missing")), ["quiet: only the hint is missing"])

    def test_one_word_is_not_a_reason(self):
        self.assertEqual(self.reasons(handler("pass  # quiet: ok")), [None])

    def test_another_comment_is_not_a_reason(self):
        self.assertEqual(self.reasons(handler("pass  # this should never happen in practice")), [None])

    def test_the_words_in_a_string_are_not_a_reason(self):
        self.assertEqual(self.reasons(handler("log.debug('quiet: only the hint is missing')")), [None])


class AnyCommentAsAReason(unittest.TestCase):
    """For a project that does not know the two words yet: a sentence in the handler will do, and is shown."""

    def reasons(self, comment, **options):
        return [h.reason for h in tool.python_handlers(handler("pass  " + comment), comments=True, **options)]

    def test_a_sentence(self):
        self.assertEqual(self.reasons("# the file may be gone by now"), ['"the file may be gone by now"'])

    def test_the_two_words_still_come_first(self):
        self.assertEqual(self.reasons("# the file may be gone, quiet: only the hint is missing"), ["quiet: only the hint is missing"])

    def test_a_word_or_two_is_not_a_sentence(self):
        for comment in ("# ignore", "# best effort", "# ignore errors here"):
            with self.subTest(comment=comment):
                self.assertEqual(self.reasons(comment), [None])

    def test_a_note_for_a_program_or_for_later_is_not_a_reason(self):
        for comment in ("# noqa: BLE001 and some more words", "# pylint: disable=broad-except,unused-variable for now ok", "# type: ignore because of the stubs",
                        "# TODO: tell the user about this", "# pragma: no cover on this line", "# nosec B110 on this very line"):
            with self.subTest(comment=comment):
                self.assertEqual(self.reasons(comment), [None])

    def test_a_comment_above_the_try(self):
        text = "# the adapter may not know this one yet\ntry:\n    ask()\nexcept OSError:\n    pass\n"
        self.assertEqual([h.reason for h in tool.python_handlers(text, comments=True)], ['"the adapter may not know this one yet"'])

    def test_the_docstring_says_what_comes_back(self):
        text = 'def names(x):\n    """The names on the device.\n\n    Returns None when it cannot be reached.\n    """\n    try:\n        return ask(x)\n    except OSError:\n        return None\n'
        self.assertEqual([h.reason for h in tool.python_handlers(text, comments=True)], ['"Returns None when it cannot be reached."'])
        self.assertEqual([h.reason for h in tool.python_handlers(text.replace("Returns None", "Gives up"), comments=True)], [None])
        self.assertEqual([h.reason for h in tool.python_handlers(text)], [None])

    def test_a_docstring_of_three_words_explains_nothing(self):
        text = 'def names(x):\n    """Names or None."""\n    try:\n        return ask(x)\n    except OSError:\n        return None\n'
        self.assertEqual([h.reason for h in tool.python_handlers(text, comments=True)], [None])

    def test_suppress_outside_any_function(self):
        self.assertEqual(why("with suppress(OSError):\n    work()\n", comments=True), ["suppress() drops it"])

    def test_not_unless_it_is_asked_for(self):
        self.assertEqual([h.reason for h in tool.python_handlers(handler("pass  # the file may be gone by now"))], [None])


class WhereItLooks(unittest.TestCase):
    TWO = handler("pass") + handler("pass").replace("load", "save")      # handlers on lines 4 and 9

    def test_line_numbers(self):
        self.assertEqual([h.line for h in tool.python_handlers(self.TWO)], [4, 9])

    def test_only_handlers_with_a_new_line(self):
        self.assertEqual([h.line for h in tool.python_handlers(self.TWO, new={10})], [9])
        self.assertEqual([h.line for h in tool.python_handlers(self.TWO, new={3})], [])

    def test_the_head_is_the_handler_without_its_comment(self):
        self.assertEqual(tool.python_handlers(handler("pass"))[0].head, "except Exception:")
        self.assertEqual(tool.python_handlers(handler("pass", "except Exception:      # never mind"))[0].head, "except Exception:")


if __name__ == "__main__":
    unittest.main()
