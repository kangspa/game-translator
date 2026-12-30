# game-translator

## About

- What it is: a Windows desktop app that reads the text on the running game client's current screen, translates it, and shows the translation in front of or on top of the game.
- Entry points: `src/game_translator/__init__.py` (`main`), run with `uv run game-translator`.
- Product constraints: translation must feel fast, so measure latency when choosing or changing capture, OCR or translation. Ship as one Windows exe the user starts and quits, with no separate database or server to set up.
- Not in scope: reading or writing game memory, injecting into or hooking the game process, sending input to the game. Work only from captured screen pixels, so anti-cheat has less reason to flag the app.
- Not decided yet: target game, source and target languages, OCR engine, translation engine, overlay style (separate panel or drawn over the original text). Ask the user before committing to one, then replace this line with the decision.

## Environment

- The project is managed with uv. The Python version is pinned in `.python-version`; do not change it unless asked.
- Run every command through uv: `uv run <command>` (e.g. `uv run pytest`). Never use `pip install` or the system Python.
- Add dependencies with `uv add <package>` (dev tools: `uv add --dev <package>`). Never edit `uv.lock` by hand.
- Before adding a package, check the standard library and the packages already in `pyproject.toml`.

## Code

- Follow the layout already in the repo (src layout: `src/game_translator/`, tests in `tests/`).
- Type hints on public functions and on anything crossing a module boundary.
- Prefer the standard library: `pathlib` over `os.path`, `dataclasses` or the project's existing models over ad-hoc dicts.
- Validate input where it enters the app (requests, files, CLI args, environment variables), not deep inside.
- Do not catch broad `Exception` just to keep going; catch what you can handle, and let the rest surface.
- Tests use pytest and live in `tests/`, mirroring the module they test.

## Checks before claiming done

Run all of these and quote the result:

```bash
uv run ruff format --check .
uv run ruff check .
uv run pytest
```

- No type checker is configured.
- If formatting fails, run `uv run ruff format .` and re-check. Do not silence lint rules with `# noqa` unless you add a one-line reason.

## How to work

Shared by Claude Code and Codex. Both agents read this file, so change the rules here, not in a separate `AGENTS.md`.

### Before coding

- Read the task and the code it touches. List every place the change must reach: callers, tests, fixtures, config, exports. Check what it could break for users: data it would destroy or expose, callers that stop working. That is the scope; extra features are not.
- State your assumptions explicitly. If a simpler approach exists, say so, and push back when warranted.
- Ask or build:
  - If the request has several readings that lead to different results, or a wrong guess would waste the work, stop, name what is unclear, and ask. Do not pick an interpretation silently.
  - If it is only vague about scope ("build me X"), build the smallest version that does the core job and name in one line what you left out.

### The smallest complete change

Take the first option that fully works:

1. Does it need to exist? Skip features, options and flexibility nobody asked for.
2. Already in this codebase (a helper, component, service, pattern)? Use it the way the surrounding code does.
3. Standard library or a platform feature? Use it, unless the project has its own.
4. An installed dependency? Use it. Never add a dependency for a few lines.
5. Otherwise: the minimum code that works.

- No abstractions for single-use code, no config or "for later" code nobody asked for, no error handling for impossible scenarios. If you wrote 200 lines and it could be 50, rewrite it.
- Be lazy about the solution, never about the change: finish every part the task needs, including the callers, tests and fixtures your change breaks.
- Between options of equal size, take the one that is correct on edge cases. A one-liner that needs decoding is not short.
- Comment only the why the code cannot show, in one line. A shortcut with a known limit gets a comment: `shortcut: <the limit>, <when to upgrade>`.
- Never cut: validation at trust boundaries, error handling that prevents data loss, security, accessibility, anything the user asked for.

### Surgical edits

- Every changed line should trace directly to the user's request.
- Do not "improve" adjacent code, comments or formatting. Do not refactor what is not broken. Match the existing style and structure.
- Remove imports, variables and functions that your change made unused. Pre-existing dead code: mention it, do not delete it unless asked.
- Bug fix: before editing, find every caller of the function you touch, then fix the root cause once in the shared code.
- Code you move or merge keeps its error handling and validation.

### Verify before claiming done

- Turn the task into a checkable goal: a bug gets a test that reproduces it, then passes; validation gets tests for invalid input; a refactor keeps tests passing before and after.
- For multi-step work, state a short plan with a check for each step (`1. step → verify: check`).
- New non-trivial logic (a branch, a loop, a parser, money or security, a new script) leaves one small test or an assert-based self-check. Trivial changes need none.
- **No completion claims without fresh evidence.** Before saying something is done, fixed or passing, run the checks listed above in this turn, read the full output and exit code, and quote the result. If it fails, report the real status with the output.
- After a code change, end with one line: what you skipped or did not verify, and any risk the user must know.

## Orca orchestration

- Applies only when you run inside Orca and you are the agent the user talks to. If your prompt has Task and Dispatch IDs, you are a worker: do only that task and do not start workers.
- Small change (one area, a few files): do it yourself. Do not start workers.
- Larger change that splits into independent parts: use the `orchestration` skill. Show the split in a few lines, then start the workers without waiting for approval.
  - Give each worker that edits code its own worktree (`--worktree new-child`). Never let two workers edit the same files.
  - A new worktree starts from the project's default base branch, not yours. If workers need your current work, commit it first and pass `--base-branch <your-branch>`. In a multi-repo workspace, also pass `--repo` and do this for each repo.
  - At most 3 workers at once.
  - Claude workers: design-heavy work, UI, refactoring. Codex workers: well-specified implementation, tests, bug hunting.
- Do not start a review worker or call Codex for a review unless the user asks for one.
- When workers finish, read their diffs, merge their branches into the current branch, run the project's checks, then report: what changed, check results, what is left.
- When the user asks to compare several solutions, give the same task to each worker in its own worktree, compare the results, merge only the best one, and say why.
- Never push, open a PR, or delete a worktree that has unmerged work unless the user asks.
