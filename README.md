# who-sees-it

Two questions about a change: would its test have caught the fault, and who sees it when this fails?

A fix comes with a test, and the test is green. That proves little, because the test may have been green while the fault was still there. The way to find out is to take the fix out again and look.

who-sees-it reads **one change**, such as a branch or a pull request, and asks:

1. **For a fix:** does its test really see the fault? The tool takes the fix out in a copy and runs the test again. It has to go red.
2. **For a new error handler:** if this fails, does anybody find out? If not, show the failure, or write one sentence that says why that is fine.

It is one file for Python 3.9 or newer, with nothing to install. The first check works with any test command. The second reads Python, JavaScript and TypeScript.

Made by Tommy Martin.

## A fix and its two tests

A fix names two tests in its commit message:

```
fix: midnight is hour 0, not 24

Red-without-fix: tests/test_clock.py::test_midnight
Still-works: tests/test_clock.py::test_noon
```

The first one saw the fault. The second one covers something the fix could have broken. Fixes that only change documentation are not asked.

```
$ python3 who_sees_it.py fixes main --prove "python -m pytest -q {test}"
5d1c0e2ab  fix: midnight is hour 0, not 24
    tests/test_clock.py::test_midnight stays green without the fix, so it would not have caught the fault
who-sees-it: 1 fix: 0 proved, 1 not proved
```

`--prove` makes a second copy of the project, runs both tests, puts the old code back in the copy and runs them again. It reports a fix when:

- the first test stays green without the fix;
- the first test is red only because it calls something the fix added, so it never saw the fault;
- either test is red with the fix in;
- the second test was red before the fix too.

Your own files are not touched. The command runs without a shell, so a commit message cannot smuggle one in. For other test runners use `{file}` and `{name}`: `--prove "npx jest {file} -t {name}"`.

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

A shop with no prices now looks the same as a shop that could not load them. Either show the difference, or say where it shows:

```python
    except Exception:  # seen: the page says "Prices are not loading"
        return []
```

The check passes, and it prints that sentence for whoever reviews the change. One word such as `quiet: ok` is not enough. Exit code 0 means nothing is hidden, 1 means something is, 2 means a file could not be read.

| Asked about | Left alone |
|---|---|
| `pass`, `continue`, `break`, an empty `catch {}` | the error is raised again |
| `return None`, `return []`, `return false`, `rows = []` | a log line at warning level or higher, or `print` |
| only a debug or info line | any other call, such as `show(error)` |
| `with suppress(Exception):` | a message or a variable is returned |
| `.catch(() => {})` on a promise | narrow errors such as `KeyError` or `FileNotFoundError`, whose name says what was expected |
| | only cleaning up failed, such as `close()` or `unlink()` |
| | in JavaScript, all that was tried is reading a text: `JSON.parse(t)`, `new URL(u)` |

`--strict` asks about narrow errors, clean-up and parsing too, and counts no log line as seen. `--comments` takes any comment of four words or more for a reason, for a project that does not use the two words yet. Test files are skipped unless you add `--tests`, and code in folders such as `vendor` and `node_modules` is never read. Only handlers with a new or changed line are read, so an old project can start today.

## On a pull request

```yaml
- uses: actions/checkout@v7
  with:
    fetch-depth: 0
- run: |
    python3 who_sees_it.py fixes "origin/$BASE" --prove "python -m pytest -q {test}"
    python3 who_sees_it.py catches "origin/$BASE"
  env:
    BASE: ${{ github.base_ref }}
```

## What is different

- The .NET MAUI project has [its own script](https://github.com/dotnet/maui/tree/main/.github/skills/verify-tests-fail-without-fix) that takes a fix out to test its test.
- [Ruff](https://docs.astral.sh/ruff/rules/try-except-pass/) and [Bandit](https://bandit.readthedocs.io/en/latest/plugins/b110_try_except_pass.html) find Python handlers that only `pass` or `continue`. Ruff can also report every handler that catches all errors.
- [ESLint](https://eslint.org/docs/latest/rules/no-empty) finds empty blocks in JavaScript, and accepts any comment in them.
- [tightdiff](https://github.com/majidbilal/tightdiff) and [sloplint](https://www.npmjs.com/package/@dannote/sloplint) look for traces that AI agents leave in code, empty handlers among them.

The last three groups look at much more than error handlers. Keep using them. What I did not find in December 2026 is one small tool that proves a fix in any project with a test command, and one that asks for the reason in words and shows it to the reviewer.

## Tried on open projects

This is the second check, for error handlers. The first one needs commits that name their tests, and these projects do not do that.

On December 22, 2026 the tool read 1,000 commits each of four well-known projects, with `--comments`, because they do not use the two words:

| | Files read | Already explained | Asked about | Worth asking | False alarm |
|---|---|---|---|---|---|
| Django | 382 | 4 | 4 | 0 | 4 |
| Home Assistant | 899 | 7 | 13 | 4 | 9 |
| Immich | 527 | 0 | 3 | 1 | 2 |
| Zulip | 585 | 2 | 0 | 0 | 0 |
| **Together** | **2,393** | **13** | **20** | **5** | **15** |

- **Three of four questions were false alarms.** There were few of them: one question in 200 commits.
- **What the five have in common:** something failed, and the code went on as if there was nothing to find. In one, a search of the network that failed looks the same as a search that found nothing. Only a debug line tells them apart.
- **None of the five is an empty handler or one that catches everything**, so the rules for those let them pass.
- **One of the 13 explanations was accepted wrongly.** The comment beside it was about something else.

[Every one of the 33 is listed](proof/open-projects.md) with its verdict and a link to the code. The verdicts are those of an AI agent, Claude, that read each one. The rules were tuned on 1,000 newer commits of the same projects, which are not counted here, and were not changed afterwards.

## Limits

- It reads how code is written, not what it does. `report(error)` counts as telling somebody, whether it does or not.
- A reason can be wrong. It is there for a person to read.
- JavaScript is read by a small scanner, not a full parser. Page templates such as `.vue` and `.svelte` are not read.
- Python is read by the Python that runs the tool, so use one at least as new as your code.
- "Red only because something new is missing" is recognised by the usual error messages of Python and JavaScript. Other languages need a person to look.
- `--prove` runs your tests. Use it on code you would run anyway.

## Tests

```bash
python3 -m unittest discover -s tests
```

133 tests, no packages needed. They run on Python 3.9, 3.12 and 3.15, and they run the examples on this page too.
