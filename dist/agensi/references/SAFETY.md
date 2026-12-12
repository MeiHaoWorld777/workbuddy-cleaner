# What this skill can and cannot do

Written for a reviewer who wants to know exactly how far this skill reaches before approving it.

## The only destructive path

There are exactly two operations that change the user's files, and both are reversible:

1. `delete <folder>` — moves the folder into `~/.workbuddy-cleaner/trash/<id>/`
2. `delete <folder> --node-modules` — moves only `node_modules` folders into the same recycle bin

Nothing else writes to disk except `~/.workbuddy-cleaner/history.jsonl`, one line per operation.

Permanent removal happens in one place only: `purge --confirm`, which empties that recycle bin. It refuses to run without `--confirm`, and it only ever iterates the recycle bin's own children — it never walks the workspace.

## Reach

- The target must be a **direct child** of the workspace root (`~/WorkBuddy` by default).
- Names containing `/`, `\`, `..`, `\0`, or a drive prefix are rejected before anything is resolved.
- Symlinks are refused, both as targets and inside the recycle bin.
- After resolving `realpath`, the parent must equal the resolved workspace root. A path that escapes through a symlink is rejected.
- The workspace root itself cannot be `/`, `/Users`, `/System`, `/Library`, `/Applications`, `/private`, `/Volumes`, the home directory, a Windows drive root, `SystemRoot`, `Program Files`, `ProgramData`, or any of the standard Linux system directories. A non-default root additionally requires `--allow-custom-root`.
- The folder chain containing the skill itself is protected and cannot be deleted.
- More than 20 folders in a single command requires `--allow-many`.

## Read-only operations

- `scan`, `topfiles`, `files`, `history` — read directory sizes and metadata only.
- The WorkBuddy task database is opened with SQLite `mode=ro`. Three columns are read: `cwd`, title, status, and deletion timestamp. Message bodies are never read or stored.
- No network access of any kind. The skill makes no outbound connections.

## Restore correctness

- `restore <id>` refuses if the target path already exists, so it never overwrites newer work.
- It refuses if the recorded origin is no longer inside the workspace that produced the record.
- It refuses if the recorded recycle-bin path is outside the recycle bin.
- The history file is rewritten through a temporary file and an atomic replace.

## Failure behaviour

- Each folder is processed independently; one failure does not stop the rest, and it is reported rather than swallowed.
- `--older` on `purge` uses the recorded deletion time, not the file's own modification time, so recently deleted items are not swept away because their contents are old.

## What the user should be told

After any deletion: the restore id (`history` shows it), that `restore <id>` undoes it, and that space is only freed by `purge --confirm`.
