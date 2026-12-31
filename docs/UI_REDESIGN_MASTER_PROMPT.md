# ZiMiL / Dooz Mind Smart — Master UI Redesign Prompt

## Mission
Redesign the complete visual experience of ZiMiL / Dooz Mind Smart into a cohesive, premium, Arabic-first AI workspace. The result should feel like a calm, intelligent command center rather than a collection of unrelated admin pages. Improve hierarchy, clarity, consistency, accessibility, responsiveness, and visual polish while preserving every existing capability.

## Non-negotiable preservation contract
1. Treat the current application behavior as the source of truth. Do not rename, remove, repurpose, or duplicate existing DOM IDs, data attributes, form names, routes, query parameters, API endpoints, request methods, payload keys, event contracts, storage keys, service-worker behavior, or JavaScript globals.
2. Do not rewrite, refactor, minify, or reorganize business logic merely to make the UI easier to style. Keep UI changes in CSS and narrowly scoped markup additions only where necessary.
3. Never change authentication, authorization, session creation/expiry, password hashing, owner/user roles, guest scopes, biometric checks, CSRF/security controls, secret handling, rate limits, or credential storage as part of this redesign.
4. Preserve all controls and their current actions. A button must continue to invoke the same existing handler and produce the same request. Do not introduce fake controls, placeholder interactions, or decorative elements that look interactive.
5. Preserve all content, labels, warnings, legal notices, privacy messages, confirmation steps, and owner-only visibility rules. Improve presentation, not policy.
6. Keep the original main branch untouched. Work only on the dedicated redesign branch and deliver changes as reviewable commits / pull request. Never merge without explicit owner approval.
7. If a component's behavior is unclear, inspect its event wiring and server handler before editing. If a change could affect behavior, do not make it until the dependency is understood.

## Product experience
- Product: ZiMiL (زميل), a personal Arabic-first AI assistant, local-first in its architecture, with chat, voice, memory, tools, learning, research, agent operations, owner controls, and companion pages.
- Brand tone: intelligent, capable, trustworthy, warm, modern, Egyptian-Arabic friendly, never childish or noisy.
- Primary usage: Android/mobile browser first, then tablet and desktop. Support narrow screens, touch targets, browser safe areas, keyboard navigation, and long Arabic content.
- Language direction: Arabic RTL as the primary experience; preserve LTR rendering for code, URLs, identifiers, model names, numbers, and technical data. Do not break existing language switching or mixed-language content.
- Theme: deep ink / midnight surfaces with restrained cyan-blue accent, balanced contrast, subtle depth, and clear semantic success/warning/danger states. Keep the existing light/dark theme behavior if present; do not force a theme that bypasses user preference.

## Visual direction
Create a premium “AI operations workspace”:
- Background: layered deep navy/ink, subtle radial ambient lighting, restrained gradients.
- Surfaces: clear elevation system (base, panel, raised panel, floating overlay) with consistent borders and shadows.
- Accent: electric cyan / blue used sparingly for primary actions, active navigation, focus, and key highlights.
- Typography: Arabic-capable system stack, strong hierarchy, readable line-height, consistent weights, tabular numerals for metrics.
- Shape language: consistent medium rounded corners; avoid excessive pill shapes and oversized radii.
- Motion: short, purposeful transitions (roughly 140–220ms); respect prefers-reduced-motion; no distracting looping animations.
- Icons: consistent size, stroke weight, alignment, and accessible labels; avoid mixing unrelated icon styles.
- Density: compact but breathable. Keep high-frequency chat actions reachable and secondary controls organized.
- Avoid visual clutter, decorative neon overload, low-contrast text, giant headings, and unnecessary cards nested inside cards.

## Global design system
Define CSS custom properties for:
- Color tokens: page background, elevated background, panel, panel-hover, border, strong text, muted text, accent, accent-hover, accent-soft, success, warning, danger, info.
- Typography: font family, scale, weights, line heights, letter spacing.
- Spacing: a consistent 4px-based scale.
- Radius: small, control, card, overlay.
- Elevation: subtle, panel, floating.
- Interaction: focus ring, hover, pressed, disabled, selected.
- Layout: page max-width, sidebar width, header height, safe-area spacing.
Use the same tokens across the main chat and all standalone pages. Prefer shared CSS over duplicated page-specific declarations. Scope selectors carefully; avoid broad selectors that could unexpectedly restyle hidden proxies, embedded widgets, code output, audio/video, or third-party content.

## Main chat workspace
- Header: compact brand identity, clear connection/status indicator, new-chat action, theme control, and one obvious command/navigation entry point.
- Navigation: organize existing tools and destinations into a discoverable, searchable or grouped control center without removing existing hidden proxy buttons or changing their IDs.
- Conversation: improve message rhythm, readable measure, role distinction, metadata hierarchy, streaming/thinking states, error/retry states, and code/quote/list rendering.
- Composer: make the text entry area the visual anchor; maintain all current mode/model selectors, attachment, camera, vision, voice, wake-word, study, tools, and owner actions. Improve wrapping and mobile ergonomics without hiding capabilities.
- Message actions: align copy, feedback, speech, correction, and other existing actions consistently and keep their current handlers.
- Drawers/modals: consistent headers, close affordances, scrolling, focus visibility, responsive sizing, and safe-area handling.
- Empty/loading/error states: calm, informative, and actionable; never imply a task succeeded before the existing code confirms it.

## Companion pages and dashboards
Apply the same visual system to every existing page, including (but not limited to):
- Smart hub / control center
- Analyze-me / personality analysis
- Coaches and shared mind
- HQ / owner command center
- Logic lab and tools
- Terms and informational pages
- Any additional HTML pages discovered in the repository
Each page should have:
- A consistent top bar and navigation language.
- Clear page title, concise context, and sensible content grouping.
- Consistent buttons, inputs, tabs, tables, badges, alerts, cards, empty states, and loading states.
- Responsive layouts that collapse cleanly on mobile.
- Readable overflow behavior for tables, logs, code, and long text.
Do not force all pages into an identical layout if their tasks differ; unify the design language while preserving task-specific information architecture.

## Accessibility and usability
- WCAG-minded contrast for text and controls.
- Visible :focus-visible state.
- Semantic buttons and links, accessible names, labels, and status announcements where already supported.
- Touch targets ideally 44px on primary mobile controls.
- No color-only status communication.
- Respect reduced motion and text zoom.
- RTL-aware logical properties (margin-inline, padding-inline, inset-inline).
- Ensure modal/drawer content remains reachable with keyboard and screen readers.

## Responsive requirements
- Mobile: one-column flow, compact header, wrap controls intentionally, no horizontal page overflow, sticky composer behavior preserved, respect env(safe-area-inset-*).
- Tablet: use available width efficiently; avoid stretched narrow content.
- Desktop: use a deliberate max-width and optional side navigation / multi-column dashboard layouts only where they improve task completion.
- Test portrait and landscape, narrow Android viewport, and desktop widths.

## Security and data boundaries
- Never display raw secrets, session tokens, password hashes, private user details, or hidden owner-only data.
- Do not change the meaning or visibility of authentication, owner controls, guest restrictions, or privacy disclosures.
- Do not place credentials in URLs, HTML, CSS, logs, screenshots, or test fixtures.
- Visual previews must use synthetic data only.

## Implementation strategy
1. Inventory all pages, CSS, scripts, IDs, event listeners, API calls, server routes, and authentication boundaries.
2. Record a baseline of existing behavior and identify shared components and duplicated styles.
3. Build the shared token layer and component primitives first.
4. Apply changes incrementally: main chat, hub, then companion pages in small batches.
5. For each touched page, verify every original ID and every existing control remains present and wired.
6. Avoid changing JavaScript unless a strictly necessary visual state hook cannot be expressed in CSS. Any such change must be tiny, documented, and separately reviewed.
7. Update asset/cache versioning only when required, and ensure service-worker cache behavior remains correct.
8. Run syntax checks, static checks, route/API smoke checks, responsive checks, and regression checks after each batch.
9. Compare screenshots at mobile/tablet/desktop and verify RTL/LTR mixed content.
10. Report changed files, preserved behavior, tests actually run, known limitations, and any item that still needs human verification.

## Definition of done
- All discovered UI pages use the same design language.
- No existing feature, button, command, route, API, permission boundary, or data flow is removed or changed.
- No console errors, broken links, missing assets, overflow regressions, or inaccessible controls in tested paths.
- Main chat, login/account flows, owner-only views, guest views, hub, and companion pages pass their applicable smoke tests.
- Service worker and cache behavior are explicitly checked if assets or cache names change.
- All modifications are isolated on the redesign branch and submitted for review; main is not merged automatically.

## Working rule
When uncertain, preserve the existing implementation and ask for inspection rather than guessing. Visual quality is important, but correctness, privacy, compatibility, and user trust come first.
