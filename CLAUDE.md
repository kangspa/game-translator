# game-translator

## About

- What it is: a Windows desktop app. The user picks a game, closed or running, and the app translates the game's text into Korean inside the game itself, keeping the original text style. The target language can be changed in the app.
- Target games: single-player games that run locally (Steam and similar). Source languages are mainly Chinese, Japanese and English.
- Entry points: `src/game_translator/__init__.py` (`main`), run with `uv run game-translator`.
- Ship as one Windows exe the user starts and quits, with no separate database or server to set up. Model files are too large for the exe, so they are downloaded to `%LOCALAPPDATA%\game-translator` on first use.

### How text gets replaced

- Default: change the text inside the game client. Reading game memory, loading a plugin into the game process and changing game files are allowed. Back up every game file you change, and make uninstall restore the original.
- There is no single method for every game. Each engine or game gets its own adapter: `unity_mod.py` (Unity Mono: BepInEx 5 + XUnity.AutoTranslator, plus `plugins/teamcherry` for Silksong; Unity IL2CPP: BepInEx 6 + the same translator), `sts2_mod.py` (Slay the Spire 2 and its mods: `plugins/sts2`), `unreal_mod.py` (Unreal: UE4SS + a Lua mod that exchanges texts with the app through files). Other Godot games: to be built. Say so in the app when a game has no adapter; do not fail silently.
- A finished translation that fits only one mod is a separate mod of that game in `mods/`, never a part of the app or its exe. `mods/` stays on the PC and is not committed, because it holds the mod author's own lines. The app itself leaves text in pictures as it is.
- Screen capture + OCR is only an option the user turns on, for games where they do not want to touch the client.
- Do not build an overlay or a click-to-translate window unless asked: they can block or trigger the game's own input.
- Do not build anti-cheat bypasses. If a game has anti-cheat, warn and offer the OCR option.

### Translation quality

- Game terms win over general meaning. Use them in this order: official target-language text found in the game's files, terms learned from earlier lines of the same game (`LearnedTerms`), then the model. Users do not edit terms. Example from Slay the Spire 2's own files: Block is "방어도", Plating is "판금".
- A wrong term is worse than no translation: if the result drops a glossary term, a placeholder or a markup tag, show the original text.
- Keep dialect, accent and speech level of character lines in the translation.
- Translation must feel fast. Measure latency when changing the model, prompt or adapter, and never translate the same line twice.
- Models run on llama.cpp's Vulkan build. Default: PLaMo 3 Translate 2B (`Q4_K_M`), because the app is for personal, non-commercial use; its licence needs the "Built with PLaMo" credit, and a registration before any commercial use. The other choice: Gemma 4 E4B (`Q4_K_M`), as good but larger and slower. `README.md` has the comparison, the models that failed it and why the engine stays.
- Offer a model in the app (`MODELS` in `model.py`) only after the same comparison: wrong plus untranslated lines at most 5 points above Gemma 4 E4B, and not slower.
- Other models are fine up to about that size, CPU translators included. The game needs VRAM too, so smaller is better at equal quality.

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
