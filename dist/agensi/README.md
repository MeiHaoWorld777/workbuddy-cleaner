# WorkBuddy Cleaner

Deleting or archiving a task inside WorkBuddy removes it from the task list. It does **not** remove the task's folder under `~/WorkBuddy/<timestamp>/`. Those folders keep growing until the disk is full, and the space is usually `node_modules` and exported media rather than your documents.

This skill finds those folders, maps each one back to its task, shows the largest files inside them, and removes a folder together with everything in it — into a recycle bin, not into oblivion.

```bash
python3 scripts/wbclean.py scan
python3 scripts/wbclean.py topfiles --limit 15
python3 scripts/wbclean.py delete 2026-08-02-14-05-11            # preview only
python3 scripts/wbclean.py delete 2026-08-02-14-05-11 --confirm  # move to recycle bin
python3 scripts/wbclean.py history
python3 scripts/wbclean.py restore <id>
```

- Requires Python 3.9+. No dependencies, no network access.
- Works on macOS, Windows and Linux.
- Every deletion is reversible until you run `purge --confirm`.

See `references/SAFETY.md` for the full list of guardrails.
