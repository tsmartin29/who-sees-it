# who-sees-it

Two questions about a change. Would the test of this fix have caught the fault? And if something new fails, who finds out?

A fix comes with a test, and the test is green. That proves little, because the test may have been green while the fault was still there. The way to find out is to take the fix out again and look.

who-sees-it reads **one change**, such as a branch or a pull request, and asks:

1. **For a fix:** does its test really see the fault? The tool takes the fix out in a copy and runs the test again. It has to go red.
2. **For a new error handler:** if this fails, does anybody find out? If not, show the failure, or write one sentence that says why that is fine.

Made by Tommy Martin.

## Get it

It is one file, for Python 3.9 or newer, with nothing to install:

```bash
curl -O https://raw.githubusercontent.com/tsmartin29/who-sees-it/main/who_sees_it.py
```

Put the file anywhere and run it inside your project, which has to be in git. In the commands below, `main` is the branch your change started from. **Commit your change first:** the tool reads commits, not files that are still open.

The first check works in any language, with any command that can run one test by its name. The second reads Python, JavaScript and TypeScript.

## A fix and its two tests

A fix names two tests in its commit message. The first one saw the fault. The second one covers something the fix could have broken.

```
fix: midnight is hour 0, not 24

Red-without-fix: tests/test_clock.py::test_midnight
Still-works: tests/test_clock.py::test_noon
```

```
$ python3 who_sees_it.py fixes main --prove "python3 -m pytest -q {test}"
5d1c0e2ab  fix: midnight is hour 0, not 24
    not proved: tests/test_clock.py::test_midnight stays green without the fix
who-sees-it: 1 fix: 0 proved, 1 not proved, 0 could not be checked
```

This test looked at one o'clock, and one o'clock was never wrong. Once it looks at midnight, the same command says:

```
7f81d60f3  fix: midnight is hour 0, not 24
    proved: tests/test_clock.py::test_midnight goes red without the change to clock.py
      | E       assert 24 == 0
      | tests/test_clock.py:4: AssertionError
      | FAILED tests/test_clock.py::test_midnight - assert 24 == 0
    and tests/test_clock.py::test_noon stays green
who-sees-it: 1 fix: 1 proved, 0 not proved, 0 could not be checked
```

With `--prove`, the tool makes a second copy of the project and runs both tests there. Then it puts the old code back in the copy and runs them again. In the end it puts the fix back in, and the first test has to turn green again. There are three answers:

- **proved:** the first test goes red with the old code, and the second stays green. The tool says which of the changed files made the difference, and shows what red looked like. So you can see for yourself that the test met the fault and nothing else.
- **not proved:** the first test stays green with the old code. Or the second test was red before the fix too.
- **could not tell:** something else may be the reason. The tool says what it saw, shows what the test printed, and does not blame the fix.

A test can be red for many reasons that have nothing to do with the fault. In these cases the answer is "could not tell":

- A test is red even with the fix in, or stays red when the fix is back.
- It calls something new that the old code does not have, or the old code cannot be built with it.
- It goes red only when something other than the changed code is put back too: a new file, a data file, a helper that only tests use, or a build file with a list of tests.
- It goes red without printing anything, so nobody can see why.
- The command runs no test with this name, or the test never reads the code in the copy, for example because it runs an installed version. For Python, `PYTHONPATH=folder/with/the/code` in front of the command can help.
- The fix and its test are in the same file, as is usual in Rust.

Good to know:

- Your own files are not touched, and no git hooks run in the copy.
- The copy holds what is in git, plus links to `.venv`, `venv` and every `node_modules`, also one in a folder such as `frontend`. For anything else your tests need, such as a settings file, add `--link .env`.
- It never runs the whole suite, only the two named tests, five to nine times for each fix. A test that fails now and then can still fool it.
- In your test command, `{test}` stands for `tests/test_clock.py::test_midnight`. Other test runners may want `{file}` and `{name}`: `--prove "npx jest {file} -t {name}"`.
- The command runs without a shell, so a commit message cannot smuggle one in.
- A commit is a fix when its first line starts with fix, fixes, fixed, bugfix or hotfix, also after a word and a colon (`ui: fix ...`), and when it changes more than documentation. With `--word` you can use your own word. Merge commits are not read, so the two names have to stand in the commit itself.
- Without `--prove` it only checks that both tests are named and exist.

Why this is worth asking: in 4,000 commits of Django, Home Assistant, Immich and Zulip, 1,038 say in their first line that they fix something, and change more than documentation. 434 of those change no test file. That does not say that they are wrong or were never tested. It says that the commit does not show it.

## A new error handler

Code that catches an error and carries on is easy to miss in a review. The tests stay green, the page shows an empty list, and nobody knows the data was never loaded. It is also the quickest way for an AI coding agent to make an error go away.

```python
def load_prices():
    try:
        return fetch("/prices")
    except Exception:
        return []
```

```
$ python3 who_sees_it.py catches main
shop/prices.py:4  except Exception:  (returns [])

1 new error handler nobody would see (1 file read)
Make the failure visible, or write in the handler who sees it, or why nobody needs to:
    seen: the status page says "sync failed"
    quiet: only the hint is missing, the button still works
```

A shop with no prices now looks the same as a shop that could not load them. Show the difference, or say where it shows:

```python
    except Exception:  # seen: the page says "Prices are not loading"
        return []
```

Now the check passes, and it prints that sentence for whoever reviews the change. A reason starts with `seen:` or `quiet:` and has at least three words.

It asks about a handler that does nothing but this:

- `pass`, `continue`, `break`, or an empty `catch {}`
- return or set an empty value: `return None`, `return []`, `return false`, `rows = []`
- write a debug or info line, or `console.log`
- `with suppress(Exception):`, or `.catch(() => {})` on a promise

It leaves a handler alone when one of these is true:

- The error is raised again, or a message or a variable is returned.
- It writes a log line at warning level or higher, or it uses Python's `print`.
- It calls anything else, such as `show(error)`.
- The name of the error says what was expected, such as `KeyError` or `FileNotFoundError`.
- Only cleaning up failed, such as `close()` or `unlink()`.
- In JavaScript, the `try` only parses a text, such as `JSON.parse(t)` or `new URL(u)`.

Only handlers with a new or changed line are read, so an old project can start today. Test files are skipped unless you add `--tests`. Code in folders such as `vendor` and `node_modules` is never read. `--strict` asks in the last three cases too, and treats every log line as unseen. `--comments` accepts any comment of four words or more as a reason, for a project that does not use `seen:` and `quiet:` yet.

## What the exit code means

| Code | Meaning |
|---|---|
| 0 | All is well. |
| 1 | A fix is not proved, or a failure is hidden. |
| 2 | The tool could not look, or could not tell: nothing is committed, no commit is a fix, a file could not be read, or something else than the fix may have made the difference. |

## On a pull request

With `who_sees_it.py` in the top folder of your project:

```yaml
- uses: actions/checkout@v7
  with:
    fetch-depth: 0
- run: python3 who_sees_it.py catches "origin/$BASE"
  env:
    BASE: ${{ github.base_ref }}
- run: >
    python3 who_sees_it.py fixes "origin/$BASE" --allow-none
    --prove "python3 -m pytest -q {test}"
  if: always()
  env:
    BASE: ${{ github.base_ref }}
```

`--allow-none` is for pull requests without a fix, and `if: always()` runs the second check even when the first one fails. Install what your tests need before these steps.

## What is different

- The .NET MAUI project has [its own script](https://github.com/dotnet/maui/tree/main/.github/skills/verify-tests-fail-without-fix) that takes a fix out to test its test.
- [Ruff](https://docs.astral.sh/ruff/rules/try-except-pass/) and [Bandit](https://bandit.readthedocs.io/en/latest/plugins/b110_try_except_pass.html) find Python handlers that only `pass` or `continue`. Ruff can also report every handler that catches all errors.
- [ESLint](https://eslint.org/docs/latest/rules/no-empty) finds empty blocks in JavaScript, and accepts any comment in them.
- [tightdiff](https://github.com/majidbilal/tightdiff) and [sloplint](https://www.npmjs.com/package/@dannote/sloplint) look for traces that AI agents leave in code, empty handlers among them.

Ruff, Bandit, ESLint, tightdiff and sloplint check much more than error handlers. Keep using them. In December 2026 I did not find a small tool that proves a fix in any project with a test command, or one that asks for the reason in words and shows it to the reviewer.

## How it was tried

**The first check** needs commits that name their two tests, and the projects below do not do that. So two AI agents, one of which had never seen its code, made 43 small projects to fool it, in Python, JavaScript, Ruby, Perl, C, Rust and shell:

- In 22 of them the fix was real. 14 were proved, and for 8 the tool could not tell. It called none of them "not proved".
- In 21 the "fix" repaired nothing: it changed only a comment, or the new test only called something new. 17 of these were not called proved. Four were: in two the test hid the error message, one test failed every second time, and in one the only change that mattered was in a file with test data. The tool named that file.

**The second check**, for error handlers, was tried on real changes. On December 22, 2026 the tool read 1,000 commits each of four well-known projects, with `--comments`, because they do not use `seen:` and `quiet:`.

| | Files read | Already explained | Asked about | Worth asking | False alarm |
|---|---|---|---|---|---|
| Django | 382 | 4 | 4 | 0 | 4 |
| Home Assistant | 899 | 7 | 13 | 4 | 9 |
| Immich | 527 | 0 | 3 | 1 | 2 |
| Zulip | 585 | 2 | 0 | 0 | 0 |
| **Together** | **2,393** | **13** | **20** | **5** | **15** |

- **Three of four questions were false alarms.** There were few of them: one question in 200 commits.
- **What the five have in common:** something failed, and the code went on as if there was nothing to find. In one, a search of the network that failed looks the same as a search that found nothing. Only a debug line tells them apart.
- **None of the five is an empty handler or one that catches all errors.** The rules of Ruff, Bandit and ESLint named above say nothing about such handlers.
- **One of the 13 explanations was accepted wrongly.** The comment beside it was about something else.

[Every one of the 33 is listed](proof/open-projects.md) with its verdict and a link to the code. The verdicts are those of an AI agent, Claude, that read each one. The rules were tuned on 1,000 newer commits of the same projects, which are not counted here, and were not changed afterward.

## Limits

- It reads how code is written, not what it does. `report(error)` counts as telling somebody, whether it does or not.
- A reason can be wrong. It is there for a person to read.
- JavaScript is read by a small scanner, not a full parser. It does not see `.then(ok, () => {})`, and it does not read page templates such as `.vue` and `.svelte`.
- Python is read by the Python that runs the tool, so use one at least as new as your code.
- Whether a test is red only because something new is missing is read from the usual error messages of common languages. That list cannot be complete, so look at what red looked like.
- `--prove` runs your tests. Use it on code you would run anyway.

## Tests

```bash
python3 -m unittest discover -s tests
```

176 tests, no packages needed. They run on Python 3.9, 3.12 and 3.15, and they run the examples on this page too.
