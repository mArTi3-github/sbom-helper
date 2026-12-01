# UI Wide Layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give every sbom-helper page one shared 1400 px page shell, keep Settings narrow and the Home tiles limited, and make the Images List table fit at 1280 px without horizontal scrolling.

**Architecture:** Global `.page-container` / `.page-container--narrow` classes in `main.css` own width and padding; `App.vue` becomes a full-width shell with `flex: 1` on `<main>`; each view opts into the shared container. The Images List table uses `table-layout: fixed`, eight percentage columns, a 1040 px floor, and a textarea that can shrink.

**Tech Stack:** Vue 3 `<script setup>`, scoped SFC styles, global CSS in `frontend/src/assets/main.css`, Vitest, Vite.

**Spec:** `docs/superpowers/specs/2026-12-01-ui-wide-layout-design.md`

## Global Constraints

- Shared maximum page width: `1400px`; narrow variant: `720px`; page padding: `2rem 1rem`.
- Settings uses `page-container page-container--narrow`.
- Home uses the wide container, but `.tiles-grid` is capped at `1200px` and centered; tiles keep `max-width: 360px`.
- `App.vue` `<main>` keeps `flex: 1` and `width: 100%`, and loses only its padding.
- Do not add `overflow-x: hidden` to `body` or to a page container.
- Navigation and footer markup/styles stay unchanged.
- Images List table floor: `min-width: 1040px`; below roughly 1072 px viewport width the wrapper scrolls.
- All user-visible behavior and text must stay unchanged.
- Frontend checks: `npm --prefix frontend run test` and `npm --prefix frontend run build`.
- One local commit per task; do not push.
- No code comments unless the file already has them.

## Review Focus

This is a CSS/layout change; the repository has no browser screenshot harness, so these are verified by CSS inspection plus the build and existing Vitest suite, and finally on the stand by the user.

- Footer stays at the bottom of short pages, especially 404. (`App.vue` keeps `flex: 1` on `<main>`.)
- Settings remains 720 px wide. (`page-container--narrow` on its root.)
- Home tiles remain at most 360 px and their grid at most 1200 px, centered inside the 1400 px shell.
- 404 is not full-width. (Its card is wrapped in a narrow page container.)
- No double vertical or horizontal page padding remains after moving padding out of `App.vue`.
- Logs keeps its `display: flex; flex-direction: column; gap: 0.75rem` layout while gaining the shared container.
- At a 1280 px viewport the Images List container is about 1248 px, above the table's 1040 px floor, so no scrollbar appears.
- The description textarea no longer has `min-width: 220px` and cannot force overflow.
- Long image names wrap instead of widening the first column.
- `duplicates_removed` and all existing table data remain visible.

---

### Task 1: Shared page shell across all pages

**Files:**
- Modify: `frontend/src/assets/main.css`
- Modify: `frontend/src/App.vue`
- Modify: `frontend/src/views/PurlResolver.vue`
- Modify: `frontend/src/views/SbomUpdater.vue`
- Modify: `frontend/src/views/SbomFixer.vue`
- Modify: `frontend/src/views/ImagesListConverter.vue`
- Modify: `frontend/src/views/DatabaseAdmin.vue`
- Modify: `frontend/src/views/Settings.vue`
- Modify: `frontend/src/views/Logs.vue`
- Modify: `frontend/src/views/HomePage.vue`
- Modify: `frontend/src/views/NotFound.vue`

**Interfaces:**
- Consumes: existing global `main.css`, existing view root classes.
- Produces: global `.page-container` and `.page-container--narrow`; every page root carries `page-container`.

- [ ] **Step 1: Add the shared container classes**

In `frontend/src/assets/main.css`, after the existing `.card` rule, add:

```css
.page-container {
  width: 100%;
  max-width: 1400px;
  margin: 0 auto;
  padding: 2rem 1rem;
}

.page-container--narrow {
  max-width: 720px;
}
```

- [ ] **Step 2: Turn `<main>` into a full-width shell**

In `frontend/src/App.vue`, replace the scoped `.container` rule:

```css
.container {
  margin: 0 auto;
  padding: 2rem 1rem;
  flex: 1;
  width: 100%;
}
```

with:

```css
.container {
  flex: 1;
  width: 100%;
}
```

Keep the `<main class="container">` markup as-is.

- [ ] **Step 3: Apply the shared container to every wide page**

For each file below, add `page-container` to the existing root class and delete the width-related root rule that is no longer needed.

| File | Root element change | Root CSS change |
|---|---|---|
| `PurlResolver.vue` | `<div class="container">` → `<div class="container page-container">` | delete the `.container { max-width: 960px; margin: 0 auto; padding: 2rem 1rem; flex: 1; }` rule |
| `SbomUpdater.vue` | `<div class="container">` → `<div class="container page-container">` | delete the `.container { max-width: 1400px; margin: 0 auto; padding: 2rem 1rem; flex: 1; }` rule |
| `SbomFixer.vue` | `<div class="container">` → `<div class="container page-container">` | delete the `.container { max-width: 960px; margin: 0 auto; padding: 2rem 1rem; flex: 1; }` rule |
| `ImagesListConverter.vue` | `<div class="container">` → `<div class="container page-container">` | delete the `.container { max-width: 960px; margin: 0 auto; padding: 2rem 1rem; flex: 1; }` rule |
| `DatabaseAdmin.vue` | `<div class="db-admin">` → `<div class="db-admin page-container">` | delete the `.db-admin { ... }` rule |
| `Logs.vue` | `<div class="logs-page">` → `<div class="logs-page page-container">` | in `.logs-page`, delete only `max-width: 1280px;` and `margin: 0 auto;`; keep `display: flex; flex-direction: column; gap: 0.75rem;` |

- [ ] **Step 4: Apply the narrow container to Settings**

In `frontend/src/views/Settings.vue`:

- Root element: `<div class="settings-page">` → `<div class="settings-page page-container page-container--narrow">`
- Delete the `.settings-page { max-width: 720px; margin: 0 auto; padding: 2rem 1rem; flex: 1; }` rule entirely.

- [ ] **Step 5: Keep the Home page wide but its tile grid limited**

In `frontend/src/views/HomePage.vue`:

- Root element: `<div class="home-page">` → `<div class="home-page page-container">`
- Delete the `.home-page { max-width: 960px; margin: 0 auto; }` rule entirely.
- On `.tiles-grid`, add `max-width: 1200px; margin: 0 auto;` and change `padding: 0 1rem 3rem;` to `padding: 0 0 3rem;`.

- [ ] **Step 6: Put 404 inside the narrow page container**

In `frontend/src/views/NotFound.vue`, wrap the existing card:

```html
<template>
  <div class="page-container page-container--narrow">
    <div class="card" style="text-align: center;">
      <h2>404</h2>
      <p>{{ t('common.pageNotFound') }}</p>
      <router-link to="/" style="color: #2563eb;">{{ t('common.goHome') }}</router-link>
    </div>
  </div>
</template>
```

- [ ] **Step 7: Run the frontend checks**

Run: `npm --prefix frontend run test && npm --prefix frontend run build`

Expected: all existing tests pass and the production build succeeds.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/assets/main.css frontend/src/App.vue frontend/src/views/PurlResolver.vue frontend/src/views/SbomUpdater.vue frontend/src/views/SbomFixer.vue frontend/src/views/ImagesListConverter.vue frontend/src/views/DatabaseAdmin.vue frontend/src/views/Settings.vue frontend/src/views/Logs.vue frontend/src/views/HomePage.vue frontend/src/views/NotFound.vue
git commit -m "style(ui): add shared wide page container"
```

---

### Task 2: Fit the Images List table at 1280 px

**Files:**
- Modify: `frontend/src/views/ImagesListConverter.vue`

**Interfaces:**
- Consumes: the `page-container` added in Task 1 and the existing eight-column table.
- Produces: a fixed-layout table with eight `<col>` widths, `min-width: 1040px`, tighter cell padding, and a shrinkable description textarea.

- [ ] **Step 1: Add a `<colgroup>` with eight columns**

In `frontend/src/views/ImagesListConverter.vue`, immediately after the opening `<table>` tag, add:

```html
<colgroup>
  <col />
  <col />
  <col />
  <col />
  <col />
  <col />
  <col />
  <col />
</colgroup>
```

- [ ] **Step 2: Set fixed table layout and column widths**

In the scoped CSS, update the `table` rule to include:

```css
table-layout: fixed;
min-width: 1040px;
```

Add column widths before the `th` rule:

```css
col:nth-child(1) { width: 24%; }
col:nth-child(2) { width: 8%; }
col:nth-child(3) { width: 9%; }
col:nth-child(4) { width: 9%; }
col:nth-child(5) { width: 9%; }
col:nth-child(6) { width: 24%; }
col:nth-child(7) { width: 8%; }
col:nth-child(8) { width: 9%; }
```

- [ ] **Step 3: Tighten cells and allow long content to wrap**

Change the shared `th, td` rule padding from `0.75rem 1rem` to `0.75rem`, and add `overflow-wrap: break-word;`.

- [ ] **Step 4: Let the description textarea shrink**

In `.description-input`, delete `min-width: 220px;`. Keep `width: 100%;` and the other properties.

- [ ] **Step 5: Run the frontend checks**

Run: `npm --prefix frontend run test && npm --prefix frontend run build`

Expected: all existing tests pass and the production build succeeds.

- [ ] **Step 6: Inspect the table CSS**

Run: `grep -n "table-layout\|min-width: 1040\|col:nth-child\|overflow-wrap\|description-input" frontend/src/views/ImagesListConverter.vue`

Expected: `table-layout: fixed`, `min-width: 1040px`, eight `col:nth-child` rules, `overflow-wrap: break-word`, and a `.description-input` rule without `min-width: 220px`.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/views/ImagesListConverter.vue
git commit -m "style(images-list): fit results table into the wide page"
```

---

### Task 3: Document the layout rules

**Files:**
- Modify: `specs/domains/web-ui.md`
- Modify: `specs/INDEX.md`

**Interfaces:**
- Consumes: the final layout from Tasks 1–2.
- Produces: current-state documentation only; no code changes.

- [ ] **Step 1: Add the shared layout section to the web UI spec**

In `specs/domains/web-ui.md`, before the existing `### Global` invariant section, add a `### Page Layout` section stating:

- every page uses the shared `.page-container` (`max-width: 1400px`, `padding: 2rem 1rem`) defined in `frontend/src/assets/main.css`;
- Settings uses `.page-container--narrow` (`max-width: 720px`);
- the Home page uses the wide container, but `.tiles-grid` is capped at `1200px` and tiles at `360px`;
- `App.vue` supplies a full-width `<main>` with `flex: 1` and no page padding;
- 404 uses the narrow container;
- the Images List table uses `table-layout: fixed`, percentage column widths, `min-width: 1040px`, and a horizontally scrollable wrapper, so it fits at 1280 px and scrolls only on narrower screens;
- the description textarea has no fixed minimum width.

- [ ] **Step 2: Update the specs index**

In `specs/INDEX.md`, add to the Task → Spec Mapping table:

```markdown
| Change page width, shared page container, or wide table layout | `domains/web-ui.md` |
```

- [ ] **Step 3: Verify the docs**

Run: `grep -n "page-container\|1400px\|720px\|1040px" specs/domains/web-ui.md specs/INDEX.md`

Expected: the new layout rules and the index row are present.

- [ ] **Step 4: Commit**

Per the feature workflow, also stage the design and plan documents in this docs commit (they are currently untracked; project AGENTS.md says `docs/superpowers/` is stored in git):

```bash
git add specs/domains/web-ui.md specs/INDEX.md docs/superpowers/specs/2026-12-01-ui-wide-layout-design.md docs/superpowers/plans/2026-12-01-ui-wide-layout.md
git commit -m "docs: document shared page layout and wide table rules"
```
