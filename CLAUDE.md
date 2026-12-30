# game-translator

## About

- What it is: a Windows desktop app that reads the text on the running game client's current screen, translates it, and shows the translation in front of or on top of the game.
- Entry points: `src/game_translator/__init__.py` (`main`), run with `uv run game-translator`.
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
