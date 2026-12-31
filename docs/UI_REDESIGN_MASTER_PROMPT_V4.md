# ZiMiL / Dooz Mind Smart — Master Redesign & Engineering Prompt v4

## 0. Mission

Rebuild the complete user experience of ZiMiL / Dooz Mind Smart into a distinctive, premium, Arabic-first AI product. The target is an internationally competitive interface: clear, confident, fast, memorable, accessible, and genuinely useful—not a recolor of the current pages.

This is a complete product-design and implementation brief. It covers every current web surface, responsive states, interactions, graphics, illustrations, motion, the owner HQ, and the future cinematic 3D headquarters. Work only on `redesign/dooz-mind-smart-ui`. Do not merge, publish, change repository visibility, or modify `main` without explicit owner approval.

## 1. Repository facts and audit baseline

The redesign branch currently contains 277 tracked files across the web UI, Python application, agent/brain modules, memory, providers, operations, voice, Telegram/web integrations, Android templates, scripts, tests, and CI workflows. The open PR #20 is a draft; it is not merged.

Known web entry points:
- `ui/index.html` — primary chat; large and highly coupled DOM, with many existing IDs and hidden action proxies.
- `ui/analyze-me.html` — assessment / personality analysis.
- `ui/coaches.html` — coaches and shared intelligence.
- `ui/hq.html` — owner operations dashboard.
- `ui/logic-lab.html` — logic and tools workbench.
- `ui/terms.html` — legal/information page.
- `ui/v250-hub.html` and `ui/v250-hub.js` — smart hub and tool navigation.
- Shared scripts include `ui/app.js`, `ui/zimil-v2.js`, `ui/sw.js`, `ui/zimil-avatar.js`.

The main chat currently loads multiple overlapping stylesheet generations: `app.css`, `zimil-unified.css`, `zimil-aurora-v3.css`, `zimil-aurora-pages-v3.css`, and `zimil-design-v4.css`. Standalone pages load `zimil-pages.css` plus the later layers. This cascade must be audited and simplified carefully; do not remove a stylesheet until all selectors and dependencies have been inventoried and regression-tested.

The current HQ page is an owner-only HTML operations dashboard. `zimil/ops/company3d.py` provides a generation path for a Sculta GLB scene, but the existence of that module does not mean the browser already has a complete cinematic, animated, explorable 3D headquarters. Treat the 3D HQ as a separate major feature with a tested fallback.

## 2. Non-negotiable safety and compatibility contract

1. Keep all existing behavior as the source of truth. Preserve IDs, data attributes, names, form semantics, routes, query parameters, endpoints, HTTP methods, request payload keys, event listeners, globals, storage keys, service-worker behavior, and feature flags.
2. Never alter authentication, authorization, session lifecycle, password hashing, roles, guest scope, biometrics, CSRF, secret handling, rate limits, or credential storage as part of visual work.
3. Never remove, rename, hide, duplicate, or repurpose a working control. Hidden action proxies must remain intact and correctly wired.
4. Do not create decorative fake buttons or pretend that an action succeeded. Every interactive affordance must map to a real existing action or be clearly non-interactive.
5. Keep owner-only data and controls protected exactly as before. Do not expose secrets, tokens, private records, or privileged API responses in client assets, screenshots, logs, or fixtures.
6. Do not change Python business logic or API contracts for cosmetic reasons. If a behavior defect is found, isolate it, prove the cause, and document it separately from the design changes.
7. Keep `main` untouched. No merge, production deployment, repository visibility change, or release without explicit approval.
8. Before editing any uncertain component, trace its HTML ID, JavaScript handler, server route, permission check, and data source.
9. Use synthetic data for all public visual previews and screenshots.
10. Keep changes in small reviewable commits. After each phase, rerun the relevant earlier checks, not just the newest test.

## 3. Product and brand direction

Brand: ZiMiL (زميل), a warm, capable Arabic-first AI companion and operating environment.

Design character:
- Futuristic but not noisy; premium but not cold; expressive but not childish.
- Strong visual signature that can be recognized without relying on generic neon gradients.
- A clear visual hierarchy, intentional whitespace, crisp typography, restrained depth, and consistent motion.
- Arabic RTL as the primary experience. Keep LTR islands for code, URLs, IDs, model names, technical values, and English content.
- Mobile-first for Android browser, then tablet and desktop.
- Preserve existing dark/light theme behavior and user preference.

Create a visual identity system with a distinctive symbol/brand treatment, consistent iconography, illustration rules, and a coherent graphic language. Avoid stock-looking dashboards, excessive glassmorphism, random emoji as primary icons, and glow effects on every component.

## 4. Design system

Define a single authoritative token layer for:
- Semantic colors: canvas, elevated canvas, surface, raised surface, border, strong text, secondary text, disabled text, primary, secondary, focus, success, warning, danger, info.
- Typography: Arabic and Latin stacks, responsive scale, weights, line heights, code typography, tabular numbers.
- Spacing: 4px-based scale with consistent page gutters and section rhythm.
- Shape: control, small card, large card, modal, pill.
- Elevation: surface, card, popover, modal.
- Interaction: hover, pressed, selected, focus-visible, disabled, loading.
- Layout: header, navigation, content width, drawer, modal, safe-area insets.
- Motion: short purposeful transitions; reduced-motion alternative.

Consolidation rules:
- Inventory all existing CSS selectors and page-specific dependencies before removing legacy layers.
- Make one canonical design-system stylesheet and only narrowly scoped page-composition styles.
- Remove duplicate declarations only after screenshot and behavior comparisons prove equivalence.
- Avoid broad selectors that affect code blocks, media, embedded widgets, hidden proxies, or third-party UI.
- Prefer logical properties for RTL/LTR.
- Ensure light mode is fully legible, not merely a color inversion.

## 5. Global shell and navigation

Design a consistent shell across all pages:
- Clear brand and page identity.
- Understandable primary navigation with grouped destinations and search/discovery where appropriate.
- Predictable back navigation and active-page state.
- Responsive navigation that remains usable with one hand.
- Consistent page headings, breadcrumbs/context, status indicators, and action placement.
- Drawers, dialogs, menus, popovers, and notifications share interaction and accessibility rules.

Do not force every page into an identical template. Unify the design language while preserving each page's task-specific information architecture.

## 6. Primary chat experience

Recompose the complete chat experience:
- Header, identity, connection and provider status.
- Conversation list / drawer and new-chat flow.
- Empty state and suggested starting actions.
- User, assistant, tool, status, warning, and error message hierarchy.
- Streaming, thinking, retry, interrupted, and completed states.
- Code, tables, citations, links, images, audio, video, and attachments.
- Copy, feedback, speak, correction, and message actions.
- Composer, attachments, camera, voice, wake word, mode/model selection, tools, and owner-only controls.
- Mobile keyboard behavior, sticky composer, safe-area spacing, scroll restoration, and long-message handling.
- Clear progress and cancellation states for long-running tasks.

Preserve every current composer mode, model selector, upload path, hidden proxy, and handler. Do not silently drop advanced capabilities to make the interface look simpler.

## 7. Companion pages

### Smart Hub
Make a task-oriented launchpad, not a wall of buttons. Group tools by user goal, show relevant status, support search/filter where it fits, and make the most-used tasks easy to reach.

### Analyze Me
Design preparation, consent, camera permission, active assessment, progress, results, interpretation, and sharing as distinct states. Preserve privacy messaging and all existing assessment logic.

### Coaches
Separate coach selection, shared brain, learning inputs, active session, and feedback. Make agent roles and status understandable without excessive cards.

### Logic Lab
Create a serious workbench with clear input/editor, execution actions, output/results, history, and error states. Preserve all tool IDs and execution contracts.

### Terms
Use a readable editorial layout with section navigation, comfortable line length, strong hierarchy, and accessible links.

### Owner HQ
Redesign the existing owner console into a high-quality operations workspace:
- System status and health summary.
- Users and accounts.
- Agent/staff overview.
- Activity and reports.
- Learning/training operations.
- Oversight and approval queues.
- Voice gate and security controls.
- Changelog and owner actions.
- Destructive actions with explicit confirmation and clear consequences.

All current owner authorization and API behavior remain authoritative. Tables must have responsive alternatives and must not become unreadable horizontal traps.

### Android and companion surfaces
Audit Android templates, accessibility service, bubble, boot receiver, shortcuts, share actions, and roadmap. Do not assume web CSS changes cover Android. Propose and implement Android-specific visual work only where the actual app surface and build process support it.

## 8. Cinematic 3D HQ

The 3D headquarters is a distinct feature, not a CSS effect.

Target:
- A rendered, explorable office with recognizable zones: command center, research, learning, creative studio, security, and agent workstations.
- Character models with licensed assets and actual animation clips: idle, walk, work, collaborate, report, and alert.
- Each virtual staff member maps to a real agent record. Display only real names, roles, tasks, scores, and statuses. Never fabricate work activity.
- Orbit, pan, zoom, reset, and guided zone focus, with touch-friendly mobile controls.
- Select an employee/workstation to open a semantic detail panel with existing permitted data/actions.
- Real-time scene updates only where supported by actual backend state.
- Reduced-motion/static mode and an accessible non-3D list/table alternative.
- Low-detail mode, capped pixel ratio, lazy loading, visibility pause, resource disposal, and graceful WebGL/model-load failure fallback.
- No unreviewed runtime model downloads; use bundled or allowlisted, versioned assets with clear licenses.

Implementation sequence:
1. Build an isolated prototype; do not replace the existing HQ.
2. Verify load, resize, touch, camera, selection, teardown, and no-WebGL fallback.
3. Evaluate optimized GLB assets and animation quality/licensing.
4. Connect to real HQ data with strict owner permissions.
5. Integrate only after device and regression tests pass.
6. Keep the existing dashboard as fallback until the 3D feature is proven.

## 9. Accessibility and responsive quality

- WCAG-minded contrast, visible focus, semantic labels, and keyboard navigation.
- Primary touch targets around 44px where practical.
- Never rely on color alone for status.
- Respect text zoom and reduced motion.
- Test RTL/LTR mixed text, Arabic wrapping, long names, tables, code, and URLs.
- No accidental horizontal overflow at 320, 360, 390, 430, tablet, and desktop widths.
- Support portrait and landscape.
- Respect browser safe-area insets and mobile keyboard.
- Pause non-essential animation when the page is hidden.

## 10. Quality gates and known CI baseline

The latest observed branch commit at audit time is `57dbe04a90e89071ab943c4dd1ab1c66091a4078`. The PR remains open and draft.

At that commit:
- UI screenshot workflow run #72 completed successfully.
- CI run #293 failed during unit tests; Python compilation, Ruff, version consistency, shell syntax, JavaScript syntax, and tree hygiene passed.
- Unit tests ran 683 tests with 2 failures and 2 skips:
  1. `tests/test_record52.py::test_hq_name_is_almqar`: `ui/index.html` has 999 newline characters while the assertion permits at most 998.
  2. `tests/test_record53.py::TestDesignDaily53::test_daily_review_cached`: design review returns 97 while the test expects 100.
- The screenshot job passed; this does not establish full visual correctness or authenticated behavior.
- Investigate whether these failures are introduced by the redesign branch or are pre-existing on the base branch before changing production logic. Do not weaken tests just to make CI green.
- The current screenshot workflow tests phone widths; expand coverage deliberately rather than claiming every route/state is tested.
- Capture and inspect screenshots for every page at narrow phone, standard phone, tablet, and desktop widths.
- Test guest, authenticated user, and owner paths with synthetic fixtures; never use live secrets.
- Verify every visible and hidden control against its original event handler and endpoint.
- Check browser console errors, failed network requests, broken assets, accessibility, keyboard paths, and reduced motion.
- Run all unit tests and CI after each stage, and rerun prior stage checks after subsequent changes.

## 11. Required phase sequence

### Phase A — Full inventory and behavior map
Create an inventory of all HTML entry points, CSS files, JavaScript modules, IDs, controls, event handlers, API routes, permission boundaries, data sources, and service-worker/cache dependencies. Record baseline screenshots and test outcomes. No visual refactor before this map is complete.

### Phase B — Design-system consolidation
Resolve conflicting stylesheet layers and establish one canonical token/component system. Preserve the existing UI and behavior. Compare before/after screenshots and run structural checks.

### Phase C — Page-by-page composition
Redesign the chat, hub, Analyze Me, Coaches, HQ, Logic Lab, and Terms. For each page: inventory controls, implement composition, verify IDs/handlers, test responsive states, compare screenshots, then rerun all prior checks.

### Phase D — Interaction and visual details
Review every button, input, select, tab, menu, modal, drawer, badge, status, empty/loading/error/success state, icon, illustration, and animation. Confirm each action has the same original effect.

### Phase E — 3D HQ prototype and integration
Build and validate the isolated 3D experience, then integrate only after all release gates pass. Preserve the 2D operations dashboard as fallback.

### Phase F — Final regression and handoff
Run all CI, screenshots, responsive, accessibility, behavior, security-boundary, and service-worker checks. Provide exact changed files, commit hashes, test outcomes, remaining risks, and preview instructions. Keep PR draft/unmerged until owner approval.

## 12. Definition of done

The project is not complete merely because the colors are unified or a screenshot workflow passes. Completion requires:
- All discovered UI pages and states redesigned consistently.
- A page-specific, task-appropriate composition for each surface.
- All original actions, IDs, APIs, permissions, and data flows preserved.
- No broken assets, console errors, overflow regressions, or inaccessible controls in tested paths.
- CI passes without weakening or deleting meaningful tests.
- Mobile and desktop screenshots reviewed.
- 3D HQ works as an actual explorable animated scene or is explicitly marked as incomplete; no mockup is presented as a finished feature.
- The owner can review the branch without merging it.
- No main-branch merge or production deployment without explicit approval.

## 13. Working instruction

Proceed incrementally and transparently. After every phase, review that phase and all earlier phases. If a test fails, identify the exact cause before editing. Do not claim full completion, visual validation, or safety unless the relevant check was actually run and passed. Correctness, privacy, and preservation of the existing product take priority over visual spectacle.
