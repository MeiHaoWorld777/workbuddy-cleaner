---
name: WorkBuddy Cleaner
description: Finds the task folders WorkBuddy leaves behind after you delete or archive a task, shows what is really taking up the space inside them, and removes a whole folder in one step — always into a recycle bin you can restore from.
summary: Cleans up leftover WorkBuddy task folders and shows what is actually eating your disk.
version: 2.2.1
tags:
  - disk space
  - cleanup
  - workbuddy
  - node_modules
  - macos
keywords:
  - free up disk space
  - delete a folder and everything in it
  - leftover task folders
  - node_modules taking space
  - Disk Utility alternative
use_cases:
  - I deleted tasks but my disk is still full
  - Find out what is taking up space in my WorkBuddy folder
  - Delete this old task folder completely
  - Remove node_modules but keep my source files
---

# WorkBuddy Cleaner

## The problem this solves

WorkBuddy gives every task its own folder under `~/WorkBuddy/<timestamp>/`. When a task is **deleted or archived inside WorkBuddy, that folder is not removed.** The task disappears from the list, the files stay on disk, and nobody notices until the disk fills up.

The space is almost never the documents. It is usually `node_modules`, exported video frames, image assets, or audio — while the actual work product is a few megabytes.

This skill finds those folders, tells you which ones belong to tasks you already deleted, shows the largest files inside them, and removes a folder **together with everything inside it** in one step.

## How to run it

The script is self-contained (Python 3.9+, standard library only, no installs).

macOS / Linux:

```bash
python3 scripts/wbclean.py scan
```

Windows:

```bat
python scripts\wbclean.py scan
```

If the user keeps their workspace somewhere other than `~/WorkBuddy`, add `--root <path> --allow-custom-root`.

## Follow this order. Do not skip step 3.

### 1. See what is there

```bash
python3 scripts/wbclean.py scan
```

Prints every folder with its size, share of the total (as a bar), the size of `node_modules` inside it, how many days it has been idle, and **which task it belonged to** — including whether that task was already deleted or archived.

### 2. See what is really big

```bash
python3 scripts/wbclean.py topfiles --limit 15
```

Lists the largest individual files across all folders, with their folder, their task, and whether that task is gone. This is the command that answers "why is this 190 MB when I only wrote two documents".

Optional flags: `--min-size 5` (only files over 5 MB), `--older 30` (only folders idle 30+ days), `--json`.

### 3. Show the user, then wait

Never delete on your own judgement. Report back in plain language:

- how many folders there are and how much they take
- which ones belong to **deleted or archived** tasks
- the two or three biggest single files, and what they are
- how much `node_modules` accounts for, if any

Then ask which ones to remove. This step is mandatory.

### 4. Preview the deletion

```bash
python3 scripts/wbclean.py delete <folder-name>
```

Lists each folder with its size, file count and full path, plus the total, and **deletes nothing**. Show this to the user and get an explicit yes.

### 5. Delete

```bash
python3 scripts/wbclean.py delete <folder-name> --confirm
```

Moves the whole folder — every file and subfolder inside it — into the skill's own recycle bin. Nothing is permanently deleted at this step.

If the user only wants the dependencies gone and the source and assets intact:

```bash
python3 scripts/wbclean.py delete <folder-name> --node-modules --confirm
```

### 6. Tell the user how to get it back, and how to finish

```bash
python3 scripts/wbclean.py history          # what was removed, with an id
python3 scripts/wbclean.py restore <id>     # put it back exactly where it was
python3 scripts/wbclean.py purge --confirm  # permanent; this is the only way to free space
```

Explain clearly: the space is only actually freed after `purge`. Until then the folder sits in the recycle bin at `~/.workbuddy-cleaner/trash/`.

## Commands

| Command | What it does |
| --- | --- |
| `scan [--json] [--older N] [--files N]` | List folders with sizes, shares, and task status |
| `topfiles [--limit N] [--min-size MB] [--older N] [--json]` | Largest individual files across all folders (read-only) |
| `files <folder> [--limit N]` | Detail for one folder |
| `delete <folder> [--confirm] [--dry-run] [--node-modules]` | Move to recycle bin |
| `history` | List deletions with restore ids |
| `restore <id>` | Put a folder back |
| `purge [--older N] --confirm` | Permanently empty the recycle bin |

## Rules you must follow

1. **Only touch `~/WorkBuddy`.** Never scan or modify the Desktop, Downloads, Documents, or anything outside the workspace.
2. **Never delete without the user's explicit yes.** `delete` without `--confirm` only previews; use that.
3. **Never bypass the recycle bin.** Do not use `rm`, `rmdir`, `del`, or any script that permanently removes files. The only permanent path is `purge --confirm`, and that needs its own confirmation.
4. **Check for real work first.** If a folder contains video, images, documents or other output, say so before suggesting deletion.
5. **Prefer `--node-modules`** when the user's goal is space, not removal. It keeps every source file and asset.
6. **Report the restore path.** After any deletion, tell the user the `history` id and that `restore` undoes it.

## What is built in to prevent accidents

- Only direct children of the workspace root can be targeted. Names containing `/`, `\`, `..` or a drive letter are rejected.
- Symbolic links are refused; real paths are resolved and must stay inside the workspace.
- System locations (`/`, `/Users`, `C:\`, `Program Files`, home directory itself) cannot be used as a workspace root.
- The script refuses to delete the folder chain it lives in.
- More than 20 folders in one command requires an extra flag.
- The task database (`~/.workbuddy/workbuddy.db`) is opened **read-only**; only task titles, status and timestamps are read. Message content is never touched.
- Every deletion is written to `~/.workbuddy-cleaner/history.jsonl`.

## Requirements

- Python 3.9 or newer, standard library only.
- macOS, Windows, or Linux.
- WorkBuddy installed, if you want folder-to-task mapping. Without it the skill still works; folders are simply listed without task names.

## Known limits

- The web interface (`serve`) needs the full project folder; it is not used in this packaged skill. Everything above works from the command line.
- Files are measured by apparent size; sparse files may look larger than they are.
- Windows paths longer than 260 characters may fail to move.
- Duplicate files across folders are not detected.
