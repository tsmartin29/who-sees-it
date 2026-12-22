# who-sees-it on four open projects

December 22, 2026. For each project the tool read the difference between 2,000 and 1,000 commits before the newest one on its main branch:

```
python3 who_sees_it.py catches <older commit> <newer commit> --comments
```

The newest 1,000 commits of each project were used to tune the rules, so they are not counted here. The rules were not changed after these numbers.

The verdicts below were made by an AI agent, Claude, that read the code of every one. **Worth asking** means that a failure could matter to somebody and the code gives no sign where it shows. It does not mean that the code is wrong. **Fine** means that the question was a false alarm.

## Django

2025-01-10 to 2026-01-12, commit [9fa4d07ce](https://github.com/django/django/commit/9fa4d07ce0729850661a31a6b37c6b48f13d2266) to [73c5e9452](https://github.com/django/django/commit/73c5e94521c5b97e27cd2fe2d5b5c2e65f402755), 382 files read.

| Handler | What it does | Verdict | Why |
|---|---|---|---|
| [django/core/handlers/asgi.py:201](https://github.com/django/django/blob/73c5e94521c5b97e27cd2fe2d5b5c2e65f402755/django/core/handlers/asgi.py#L201) | does nothing | fine | RequestProcessed and RequestAborted are the code's own signals that the work is over. |
| [django/core/paginator.py:243](https://github.com/django/django/blob/73c5e94521c5b97e27cd2fe2d5b5c2e65f402755/django/core/paginator.py#L243) | sets number to 1 | fine | A page that is not a number means page one. The method is made for that. |
| [django/db/models/aggregates.py:48](https://github.com/django/django/blob/73c5e94521c5b97e27cd2fe2d5b5c2e65f402755/django/db/models/aggregates.py#L48) | returns ('', ()) | fine | FullResultSet means that every row counts, so there is no filter to write. |
| [django/utils/html.py:493](https://github.com/django/django/blob/73c5e94521c5b97e27cd2fe2d5b5c2e65f402755/django/utils/html.py#L493) | returns False | fine | The question is whether this is an email address, and the answer is no. |

A comment or docstring already explains these:

- [django/contrib/admin/tests.py:143](https://github.com/django/django/blob/73c5e94521c5b97e27cd2fe2d5b5c2e65f402755/django/contrib/admin/tests.py#L143): "Wait for the next page to be loaded Issue in version 113+ of Chrome ... WebDriverException error is raised rather than a StaleElementReferenceException. See: https://issues.chromium.org/issues/42323468"
- [django/core/cache/backends/db.py:200](https://github.com/django/django/blob/73c5e94521c5b97e27cd2fe2d5b5c2e65f402755/django/core/cache/backends/db.py#L200): "To be threadsafe, updates/inserts are allowed to fail silently"
- [django/db/models/expressions.py:343](https://github.com/django/django/blob/73c5e94521c5b97e27cd2fe2d5b5c2e65f402755/django/db/models/expressions.py#L343): "Return the output field of this expression, or None if _resolve_output_field() didn't return an output type."
- [django/template/smartif.py:62](https://github.com/django/django/blob/73c5e94521c5b97e27cd2fe2d5b5c2e65f402755/django/template/smartif.py#L62): "Templates shouldn't throw exceptions when rendering. We are most likely to get exceptions for things like: {% if foo in bar %} where 'bar' does not support 'in', so default to False."

## Home Assistant

2026-12-03 to 2026-12-13, commit [db70b00b0](https://github.com/home-assistant/core/commit/db70b00b0a4fc9e16e5f9e098bd71e1b8f58d6d9) to [1c8e9ed83](https://github.com/home-assistant/core/commit/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37), 899 files read.

| Handler | What it does | Verdict | Why |
|---|---|---|---|
| [homeassistant/components/ffmpeg/audio.py:145](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/ffmpeg/audio.py#L145) | skips to the next one | fine | The header is not complete yet, so it reads on. |
| [homeassistant/components/homekit/__init__.py:903](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/homekit/__init__.py#L903) | writes a debug line, skips to the next one | **worth asking** | A button's trigger is left out of HomeKit, and only a debug line says so. |
| [homeassistant/components/minecraft_server/api.py:107](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/minecraft_server/api.py#L107) | writes a debug line, returns False | fine | The question is whether the server is online, and the answer is no. |
| [homeassistant/components/touchline/config_flow.py:70](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/touchline/config_flow.py#L70) | writes a debug line, returns [] | **worth asking** | A search that failed looks the same as a search that found nothing. |
| [homeassistant/components/velbus/config_flow.py:158](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/velbus/config_flow.py#L158) | suppress() drops it | fine | If the path cannot be resolved, the path as typed is compared. |
| [homeassistant/components/vesync/__init__.py:106](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/vesync/__init__.py#L106) | writes a debug line | fine | It looks again on a timer. |
| [homeassistant/components/vicare/climate.py:165](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/vicare/climate.py#L165) | suppress() drops it | fine | The error itself says that this device does not have the feature. |
| [homeassistant/components/vicare/sensor.py:1852](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/vicare/sensor.py#L1852) | suppress() drops it | fine | The same. A number stands in for the name. |
| [homeassistant/components/vicare/utils.py:211](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/vicare/utils.py#L211) | writes a debug line | fine | The same. No strings of panels means an empty list. |
| [homeassistant/components/withings/coordinator.py:159](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/withings/coordinator.py#L159) | writes a debug line, returns None | **worth asking** | Some sensors stay without a value after the set-up, and only a debug line says so. |
| [homeassistant/components/xbox/coordinator.py:516](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/xbox/coordinator.py#L516) | writes a debug line, returns None | fine | The title is asked for again the next time. |
| [homeassistant/components/zwave_js/__init__.py:253](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/zwave_js/__init__.py#L253) | returns None | **worth asking** | Without an answer the stored port is left as it was, and nothing says so. |
| [homeassistant/helpers/json.py:273](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/helpers/json.py#L273) | does nothing | fine | It is looking for exactly the value that cannot be written, and goes on to name it. |

A comment or docstring already explains these:

- [homeassistant/components/cloud/client.py:549](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/cloud/client.py#L549): "Without the backup integration there is no backup to wait for"
- [homeassistant/components/google_generative_ai_conversation/conversation.py:363](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/google_generative_ai_conversation/conversation.py#L363): "A broken connection also ends the receiving side, which raises"
- [homeassistant/components/icloud/account.py:379](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/icloud/account.py#L379): "An outage says nothing about the credentials, so let the caller decide whether setup should be retried."
- [homeassistant/components/kodi/issue.py:87](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/kodi/issue.py#L87): "Not validated yet; the notify integration reports invalid blocks"
- [homeassistant/components/seafile/coordinator.py:221](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/seafile/coordinator.py#L221): "The setting is optional, so it must not fail the refresh."
- [homeassistant/components/snmp/util.py:136](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/snmp/util.py#L136): "The MIBs are loaded when the engine is created, and pysnmp resolves ... the event loop, so the resolve stays in the loop too: the view controller shared through the engine is not safe between threads." (**wrongly accepted**: this is about something else)
- [homeassistant/components/tplink/button.py:127](https://github.com/home-assistant/core/blob/1c8e9ed8327d9da1e58a1dd56b963ed85deffb37/homeassistant/components/tplink/button.py#L127): "Try again on the next update, don't lose the other cameras"

## Immich

2026-05-11 to 2026-09-16, commit [8f4b0fce4](https://github.com/immich-app/immich/commit/8f4b0fce49051122636d6a79e7b4bddad49da6b2) to [f30488596](https://github.com/immich-app/immich/commit/f30488596cb213c5b909849e66da404045bd1443), 527 files read.

| Handler | What it does | Verdict | Why |
|---|---|---|---|
| [server/src/repositories/job.repository.ts:121](https://github.com/immich-app/immich/blob/f30488596cb213c5b909849e66da404045bd1443/server/src/repositories/job.repository.ts#L121) | returns undefined | fine | It looks again on a timer. |
| [server/src/services/integrity.service.ts:443](https://github.com/immich-app/immich/blob/f30488596cb213c5b909849e66da404045bd1443/server/src/services/integrity.service.ts#L443) | returns undefined | fine | The question is whether the file is there again. |
| [web/src/lib/managers/memory-manager.svelte.ts:206](https://github.com/immich-app/immich/blob/f30488596cb213c5b909849e66da404045bd1443/web/src/lib/managers/memory-manager.svelte.ts#L206) | returns [] | **worth asking** | A lost connection looks the same as a memory that does not exist. |

## Zulip

2026-05-21 to 2026-09-18, commit [32023d7cf](https://github.com/zulip/zulip/commit/32023d7cf71207ecf8b5733feae0d1cb5d28b73b) to [4f70677c0](https://github.com/zulip/zulip/commit/4f70677c06f7a248414121c00f95ff165cd11362), 585 files read.

No handler was asked about.

A comment or docstring already explains these:

- [zerver/lib/singleton_bmemcached.py:48](https://github.com/zulip/zulip/blob/4f70677c06f7a248414121c00f95ff165cd11362/zerver/lib/singleton_bmemcached.py#L48): "Turn on TCP keepalives, with aggressive timers, on a freshly opened ... a genuinely dead peer promptly rather than on next use. nocoverage Best-effort: never let socket tuning break cache connectivity."
- [zproject/backends.py:3990](https://github.com/zulip/zulip/blob/4f70677c06f7a248414121c00f95ff165cd11362/zproject/backends.py#L3990): "nocoverage These can be raised if SAMLResponse is missing or badly formatted. Fall through to returning None."

## Fixes that change no test file

The same 4,000 commits, read with `python3 who_sees_it.py fixes <older commit> <newer commit>`. A commit counts as a fix when its first line says so and it changes more than documentation.

| | Fixes | Change no test file |
|---|---|---|
| Django | 412 | 62 |
| Home Assistant | 53 | 10 |
| Immich | 428 | 274 |
| Zulip | 145 | 88 |
| **Together** | **1,038** | **434** |

It does not say that these fixes are wrong or were never tested.
