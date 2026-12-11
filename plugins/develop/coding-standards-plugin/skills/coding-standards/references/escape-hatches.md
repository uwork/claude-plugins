# Rule: options and fallbacks

Before adding choices, decide the one correct behavior. Fail when it should fail.

Options and fallbacks leave "we could not decide" in the code. Untested branches break unnoticed, silent fallbacks hide bugs, settings push the decision onto the user, and a flag once added can never be removed.

This rule has no detection hook. The signs depend on context and cannot be judged from the diff alone. The agent's own judgment is all there is.

## What not to create

| Escape hatch | What to do instead |
| --- | --- |
| ON/OFF via environment variables, reading env with a default | Decide one behavior and hard-code it. If a setting is really needed, make it required with no default |
| Boolean default arguments (`enabled=True`, `strict = false`) | Remove the argument and keep one behavior. If both are needed, split into separate functions |
| `except: pass` / `catch {}` / `.catch(() => null)` | Let the exception propagate. If you handle it here, catch only the types you can handle, and always record it |
| Overly broad `except Exception` | Name the exception types you expect |
| Returning a default on failure (`return None` / `return []`) | Do not express failure through the return value. Use an exception, or a value whose type represents failure (Result etc.) |
| Fallback imports of optional dependencies | Make the dependency required. If it cannot be used, do not ship the feature |
| "Just in case", "to be safe", "for now", "as insurance" code | Delete it. Code whose need you cannot justify is unneeded code |
| A switch between old and new implementations | Finish the migration. If you keep the switch, set a removal deadline |

Even if existing code has flags or fallbacks, do not add more by following its example. Failing tests are not a reason to add a fallback.

## Decision flow

Each time you write an option, exception handler or default, ask the following, one at a time.

- [ ] Will you write tests for both paths of this branch? If not, do not create the branch.
- [ ] Can you say who uses a value other than the default, and when? If not, do not make it a setting.
- [ ] If the failure is swallowed, who notices, and how? If you cannot answer, do not swallow it.
- [ ] Is this default the "correct behavior", or "a value put there to avoid deciding"? If the latter, decide.
- [ ] Does this fallback let things keep running in a broken state? If so, fail instead.
- [ ] Can you say when this flag will be removed? If not, do not add it.

The result is either (a) remove it (the default) or (b) keep it. For (b), state the kind from the table below and the three points. Include which you chose in your reply to the user.

## Allowed exceptions

The following may stay. When keeping one, write (1) the reason, (2) the removal condition or the grounds that it is permanent, (3) how its occurrence is observed. If you cannot write all three, it is not an exception.

| Kind | Condition |
| --- | --- |
| Kill switch that fails safe | For stopping things during an incident. Provided together with logs and alerts |
| Retries and timeouts for external I/O | Retry after recording the failure. State the count and conditions. Silent retries are not allowed |
| Temporary flag for a staged migration | Write the removal deadline (date or condition) in both a code comment and an Issue |
| Legitimate user preference | Things whose right answer differs per user, such as display language or theme. Settings that affect whether the behavior is correct do not count |
| Degrading at a boundary where the process must not die | Hooks, the outermost layer of a CLI, signal handlers and the like. Record that it degraded. Swallowing silently is not allowed |
| Missing required setting | Put no default and fail at startup (this is not an exception but the recommended form) |
| Real examples of anti-patterns | Test fixtures and samples explaining a rule. Placed on the assumption they will be detected. Do not add a path exclusion |

Example of how to write it:

```python
except Exception:
    # A hook must not break the user's session, so catch every exception here.
    # Permanent, since this is a process boundary (no removal planned).
    # Caught exceptions are always printed to stderr. stderr with exit 0 is not passed
    # to Claude and only stays in the debug log, so it is not silent.
    traceback.print_exc(file=sys.stderr)
```

Do not add a debug environment variable as the means of observation. "Record only when enabled" is the same as silent by default.
