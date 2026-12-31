---
version: 1
slug: "src-game-translator-ui-index-html"
primary_target: "src/game_translator/ui/index.html"
related_targets: []
---

# App window

- Scope: the one window of the app (`index.html`, `app.css`, `app.js`): game list, preparation steps, translated lines, two settings.
- Mode: Operate. Audience: Korean players about to play. Job: pick the running game, do the one thing asked, forget the window.
- Constraints: offline, Korean UI, light and dark, readable when docked narrow beside a game, lines are read-only.

## Direction contract

- **THESIS:** A bilingual facing-page book (대역본). The left page is always what is there (the game's own words, the game's state); the right page is always what it means for the reader (the translation, the one thing to do). Refuses the settings-panel look of game tools.
- **OWN-WORLD:** Paper #f4f1e8, ink #1d1c1a, oxblood #7a2e22, gutter #b9b3a3, and the same book by night. One serif (Noto Serif KR) with the original text in Georgia. A single centre gutter, line numbers in the margin, ruled text buttons. No cards, no panels.
- **STORY:** The reader sees which game is open, starts it, is told one thing at a time, and later reads original and translation side by side.
- **FIRST VIEWPORT:** Header spread: title on the left page, state and the only action on the right, ruled off. Below it the gutter runs to the bottom edge; the running game sits first at 24px with its start button on the right page.
- **FORM:** Facing-page book. The gutter itself fills with oxblood as a download runs, and each new translation opens out from the gutter. seed:c16d33ece3d014c8: "대역본", picked by the user on the decision page.
- **FINISH:** "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
