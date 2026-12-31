# game-translator

## Platform

web (HTML UI inside a Windows desktop window, WebView2)

## Stack

Delegated: static HTML, CSS and JavaScript without a framework, shown by pywebview and bundled into one Windows exe with PyInstaller. The Python app is the only backend. The UI must work offline, so no CDN fonts or scripts.

## Users

- Korean players of single-player Steam games that have no Korean, or a poor one. They are about to play, not to manage a tool.
- The UI language is Korean.

## Purpose

Translate a running game's text inside the game itself, so the player can forget the app is there.

## Main flow

1. The user opens the app, then starts the game.
2. The user picks the running game in the app and starts translating.
3. The first time for each game, the user has to close and reopen the game once, because the plugin loads only when a game starts.
4. The first time a translation model is used, the app downloads it (about 2 GB for the default).
5. The user hides the window. The app keeps working from the tray.

## Views of the same window

- Default: hidden in the tray while playing.
- Optional: kept open beside the game, to read the lines being translated (original and translation). This is for reading only. There is no editing of translations or terms.

## Settings

- Target language: Korean by default. Also English, Japanese and Simplified Chinese.
- Translation model: PLaMo 3 Translate 2B by default, or Gemma 4 E4B, which is as good but larger and slower and has no licence conditions for commercial use. Only models that passed the comparison in `README.md` are offered.
- The source language is detected automatically, so there is no setting for it.

## States that must be clear

- No game is running; a game is not supported yet; a game has anti-cheat (accounts could be banned).
- Close the game; open the game; downloading with progress; loading the model; translating; failed with the reason.
- Taking the plugin out of a game and restoring its files.

## Constraints

- Never cover the game or take focus away from it.
- One exe, no installer, no database, no account.

## Evidence

- Confirmed by the user: main flow, hidden by default, read-only list of lines.
- Assumed: UI language, the four target languages.
