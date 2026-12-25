# Sovereign Cyber Defence UI System

Use this document as the source of truth for all future pages and components in this project.

## Visual direction

- Editorial cyber-security aesthetic: high-contrast, restrained, technical, and premium.
- Warm off-white canvas with near-black typography and acid-lime highlights.
- Strong typographic hierarchy, generous whitespace, thin rules, and structured grid layouts.
- Avoid gradients, rounded SaaS cards, drop shadows, and decorative stock imagery unless explicitly requested.

## Core tokens

```css
--ink: #101815;
--paper: #f4f4ef;
--muted: #7c8580;
--line: #d7d9d1;
--lime: #c9f35a;
--acid: #d7ff6b;
--dark: #151b18;
--max: 1240px;
```

## Typography

- Display/body: `Space Grotesk`, with system sans fallback.
- Technical labels, metrics, metadata: `DM Mono`, monospace fallback.
- Headlines: tight letter spacing (`-0.06em` to `-0.07em`), compact line-height (`.92` to `.98`).
- Eyebrows: 11–12px, uppercase, `.14em` letter spacing.
- Body copy: 16–18px, line-height around `1.5–1.55`, muted green-gray.

## Layout

- Content max width: `1240px`.
- Desktop page padding: `56px 24px 100px`.
- Section spacing: roughly `96px`; mobile roughly `65px`.
- Use 1px `--line` borders and grid gaps to create the visual rhythm.
- Primary desktop grids: 2, 3, and 4 columns; collapse to one column below 850px.
- Hero sections use a two-column layout with a dark operational panel on the right.

## Shared shell

- Lime announcement bar at the top with a small technical message and underlined link.
- Header contains wordmark, simple text navigation, sign-in, contact button, and mobile menu.
- Footer is dark with a large statement, lime CTA, three link columns, and a mono legal line.
- Keep the shell consistent on every marketing route.

## Components

- `.button`: rectangular, thin black border, compact 12px text, arrow suffix.
- `.button.dark`: near-black fill with paper text.
- `.button.lime`: lime fill with dark text.
- `.card`: paper background, thin border/grid treatment, 30px desktop padding.
- `.dark-panel`: `--dark` background, paper text, muted supporting copy.
- `.stat`: top rule, large numeric value, mono uppercase label.
- `.terminal`: dark green-black panel with lime mono text and muted status lines.
- `.accordion`: horizontal rule, full-width text button, plus indicator, hidden body until open.
- `.tag`: small outlined mono label used for vendor/category metadata.

## Interaction rules

- Internal links use SPA history routing and scroll to the top after navigation.
- FAQ rows open/close in place.
- Contact and auth forms remain visually functional and show a lightweight confirmation in demo mode.
- Vendor page keeps pagination controls centered beneath the vendor grid.
- Mobile navigation replaces desktop links with a menu button and stacked panel.

## Future work

Any new page should reuse the existing shell, tokens, grid/card styles, button variants, and section hierarchy before introducing new visual patterns.
