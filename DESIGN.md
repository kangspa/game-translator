---
name: game-translator
description: A bilingual facing-page book in a small desktop window.
colors:
  paper: "#f4f1e8"
  ink: "#1d1c1a"
  faded: "#5b574d"
  accent: "#7a2e22"
  gutter: "#b9b3a3"
  paper-night: "#1c1a17"
  ink-night: "#e9e3d4"
  faded-night: "#aaa393"
  accent-night: "#e0937f"
  gutter-night: "#4d483e"
typography:
  display:
    fontFamily: "Noto Serif KR, Batang, serif"
    fontSize: "32px"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "Noto Serif KR, Batang, serif"
    fontSize: "26px"
    fontWeight: 400
    lineHeight: 1.45
  title:
    fontFamily: "Noto Serif KR, Batang, serif"
    fontSize: "24px"
    fontWeight: 700
    lineHeight: 1.35
  body:
    fontFamily: "Noto Serif KR, Batang, serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.55
  translation:
    fontFamily: "Noto Serif KR, Batang, serif"
    fontSize: "18px"
    fontWeight: 400
    lineHeight: "28px"
  original:
    fontFamily: "Georgia, Noto Serif KR, serif"
    fontSize: "17px"
    fontWeight: 400
    lineHeight: "28px"
  line-number:
    fontFamily: "Noto Serif KR, Batang, serif"
    fontSize: "12px"
    fontWeight: 400
rounded:
  none: "0px"
spacing:
  margin: "44px"
  margin-narrow: "34px"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.paper}"
    rounded: "{rounded.none}"
    padding: "5px 16px"
  button-primary-hover:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
  button-text:
    textColor: "{colors.accent}"
    rounded: "{rounded.none}"
    padding: "3px 0"
  select:
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "3px 0"
---

# Design System: game-translator

Source of truth: `src/game_translator/ui/app.css`.

## Overview

**Creative North Star: "The Facing-Page Book" (대역본)**

The window is an open bilingual book. The left page shows what is there: the game's name, its state, its original line. The right page shows what it means for the reader: the translation, or the one thing to do. Everything is type and thin rules on paper, and the same book has a night edition.

**Key Characteristics:**

- Two equal pages with one center gutter
- One serif family, one accent color
- Flat paper: thin rules instead of cards or panels
- One instruction at a time during preparation

## Colors

Warm paper and ink with a single oxblood accent. Each color is one CSS variable with `light-dark()`; the theme follows Windows. The `-night` tokens are the dark values of the same variables.

### Primary

- **Oxblood** (`--accent`): buttons, line numbers, download progress, focus ring, selection, checkbox.

### Neutral

- **Paper** (`--paper`): the only background, and text on oxblood.
- **Ink** (`--ink`): main text and the rule under the header.
- **Faded ink** (`--faded`): original lines, notes, the left page of a preparation step, disabled text.
- **Gutter** (`--gutter`): the center line, the footer rule, the border of a disabled primary button. Never text.

### Named Rules

**The Both Editions Rule.** A new color is a `light-dark()` variable with both values, never a literal in a rule.

## Typography

**Main font:** Noto Serif KR, bundled as `fonts/NotoSerifKR.woff2` (400 to 700) so it works offline; falls back to Batang.

**Game lines:** originals use Georgia. Any line in Japanese uses Noto Serif JP or Yu Mincho, and Chinese uses Noto Serif SC or SimSun, picked by the `lang` attribute. These are system fonts, not bundled.

### Hierarchy

- **Display** (700, 32px; 25px narrow): the window title.
- **Headline** (400, 26px; 21px narrow): a preparation step or empty state.
- **Title** (700, 24px): a running game.
- **Body** (400, 16px): everything else. Section headings are body size at 700; the footer is 15px.
- **Translation** (400, 18px on a 28px line) and **Original** (400, 17px on a 28px line; 15px at 1.55 narrow): a pair. Chinese lines are 18px on the wide spread, because SimSun turns to pixels below that.
- **Line number** (400, 12px): in the left margin, right-aligned.

Korean breaks between words (`word-break: keep-all`). Changing numbers use tabular figures.

## Layout

- Default window 960x640, minimum 380x380. The header and footer stay; only the middle scrolls.
- Every row is a `.spread`: two equal columns with the page margin (44px) on both sides. Header, main and footer all reserve scrollbar room so their columns line up.
- Rows are separated by space, not lines: 7px block padding in lists, 11px for translated lines, 30px above a section.
- At 620px and below, the window is docked beside a game: one column, 34px left margin, right page under left page, center line hidden. Download progress moves to the left edge.

### Named Rules

**The Two Pages Rule.** In the main area, facts and originals go left; meaning and actions go right. A new row uses `.spread` and keeps that order.

## Elevation & Depth

Flat. No shadows and no layered surfaces. The only `box-shadow` (`0 1px 0 currentcolor`) thickens an underline on hover.

## Shapes

Square corners everywhere. Lines are 1px: ink under the header, gutter color elsewhere. Download progress is 3px.

## Components

### Buttons

- **Primary:** solid oxblood, paper text. For the one action that moves the reader on (번역 시작, 다시 시도). Hover turns the fill to ink; disabled is an outline in gutter color with faded text.
- **Text:** oxblood text with a 1px underline, for every other action. Hover doubles the underline, active turns ink, disabled is faded without the underline.
- **Link:** oxblood, underlined, in the 15px footer only: the licence of the chosen model.
- **Focus:** 2px oxblood outline, 3px offset, on every control.

### Inputs

- **Select:** ink text with a 1px underline, no box.
- **Checkbox:** native, 16px, tinted oxblood.

### Preparation step

Left: why, in faded ink. Right: the one instruction, with an optional 16px note and button below.

### Translated line

Number in the margin, original left in faded ink, translation right in ink. A new translation opens outward from the gutter (`clip-path`, 0.5s).

### Gutter progress

During a download the center line fills with oxblood from the top (`scaleY`, 0.6s). The percentage is also written on the right page.

Both motions use `cubic-bezier(0.16, 1, 0.3, 1)` and are off under `prefers-reduced-motion`.

## Do's and Don'ts

### Do:

- **Do** reuse `.spread` and the five color variables before adding anything.
- **Do** check a change in light, dark, and at 400px wide.
- **Do** bundle any new interface font or asset; the window works offline.

### Don't:

- **Don't** add cards, panels, rounded corners or shadows.
- **Don't** add a second accent color or a sans-serif interface font.
- **Don't** use color or motion as the only sign of a state; write it in words too.
