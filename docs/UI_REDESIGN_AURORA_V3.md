# ZiMiL — Aurora v3 product interface direction

## Product promise
ZiMiL should feel like a focused AI operating environment, not a collection of unrelated admin pages. The visual language is called **Aurora / Deep Space**: calm dark surfaces, precise luminous accents, layered depth, and clear hierarchy. The goal is distinction without visual noise.

## Non-negotiable UX rules
1. Preserve every existing ID, route, event hook, script reference, permission check, and feature behavior.
2. Never hide a functional control merely to simplify a screenshot.
3. Every action must communicate its purpose, current state, and consequence; destructive actions need clear confirmation.
4. Use one consistent spacing, radius, type, color, focus, and feedback system across every surface.
5. Design mobile-first for one-handed use, safe-area insets, readable tap targets, and no horizontal page overflow.
6. Keep dense owner/admin information scannable: section headings, concise status labels, grouped actions, and progressive disclosure.
7. Motion is subtle and purposeful; respect prefers-reduced-motion.
8. Empty, loading, success, warning, error, disabled, and permission-denied states are part of the design—not afterthoughts.
9. Accessibility: visible focus, semantic labels, adequate contrast, keyboard reachability, and no color-only status.
10. Never claim a feature is functional based on styling or screenshot capture alone.

## Visual system
- **Canvas:** near-black indigo with faint atmospheric radial light and a restrained technical grid.
- **Surfaces:** layered midnight-blue glass panels with soft borders; elevation is conveyed by depth and contrast, not heavy outlines.
- **Primary accent:** aurora cyan/blue; violet is secondary; mint, amber, and rose are reserved for semantic states.
- **Typography:** system-first Arabic-friendly stack, strong title hierarchy, readable line-height, balanced text wrapping.
- **Controls:** consistent 44px-class touch targets where practical, clear hover/pressed/focus/disabled states, and stable geometry.
- **Cards:** consistent surface treatment, meaningful grouping, restrained hover feedback.
- **Responsive behavior:** fluid spacing and grids; horizontal scrolling only for intentionally scrollable tab/tool rails.

## Page-by-page redesign scope

### Main chat (ui/index.html)
- Recompose the visual hierarchy of header, identity/status, conversation canvas, message groups, context/status banners, composer, mode/model controls, tool rail, drawers, dialogs, and owner-only panels.
- Prioritize message readability, clear distinction between user/assistant/tool/status content, and a composer that remains easy to reach.
- Audit all hidden action proxies and visible entry points so every existing action remains reachable through the intended UI.

### ZiMiL Hub (ui/v250-hub.html)
- Give the hub a clear dashboard landing area, task-oriented navigation, grouped tool categories, and consistent tab/panel states.
- Make high-frequency destinations prominent without overwhelming the user with every capability at once.

### Analyze Me (ui/analyze-me.html)
- Structure the flow into preparation, active session, progress, results, and sharing.
- Make privacy/consent and camera states clear; present scores and traits with accessible labels and explanations.

### Coaches (ui/coaches.html)
- Separate coach selection, shared intelligence, learning inputs, and session feedback into clear zones.
- Distinguish status and quality signals from primary actions; keep long content readable on phones.

### Owner HQ (ui/hq.html)
- Treat it as an operations console: concise status overview, user and agent sections, activity, health, and owner actions.
- Use data-dense but responsive tables/cards with clear priority and safe destructive-action presentation.

### Logic Lab (ui/logic-lab.html)
- Present tools as a workbench: navigation, input/editor, execution controls, output, and history.
- Improve code readability and result scanning while preserving every tool and handler.

### Terms (ui/terms.html)
- Make legal content readable and navigable with a clear document title, section rhythm, comfortable line length, and accessible links.

## Delivery phases
1. **Foundation:** token system, shared surfaces, controls, focus, responsive baseline, reduced-motion support.
2. **Page compositions:** redesign each page's hierarchy and component layouts while preserving behavior.
3. **Interaction states:** loading/empty/error/success/disabled/permission states and responsive drawer/modal behavior.
4. **Visual QA:** screenshots at 360/390/430px and desktop widths, overflow checks, keyboard/focus review, then manual Android and authenticated flow testing.
5. **Release gate:** no merge or production deployment until the owner reviews the preview and explicitly approves.

## Current implementation note
Aurora v3 currently establishes a shared visual layer and applies it to the seven known HTML entry pages. It is the foundation, not a claim that every page has received its final bespoke composition. Page-specific layout and interaction-state passes remain part of the redesign.
