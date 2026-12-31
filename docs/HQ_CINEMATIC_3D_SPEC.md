# ZiMiL HQ — Cinematic 3D Living Headquarters

## Product definition
The owner HQ is intended to become an explorable, real-time-feeling 3D virtual headquarters. It is not a flat admin dashboard with a 3D background. The main experience is a rendered environment with animated virtual staff/agents, workstations, office zones, and camera navigation. Administrative data and actions remain available as accessible UI overlays and detail panels.

"Living" means animated virtual characters and simulated scene activity driven by real application state where available. It does not mean real people, live video of people, or a claim that agents are physically present.

## Experience
- Cinematic establishing view of the HQ with a controlled camera and clear entrance/overview.
- Distinct zones: operations/control room, research, learning, creative/video studio, security/oversight, and staff workstations.
- Virtual characters with idle, walk, sit/work, collaborate, present/report, and alert animations.
- Each character maps to an existing employee/agent record. Name, role, office, current task, score, and activity are read from real HQ data; never invent activity or imply a task is running when it is not.
- Click/tap a character or workstation to open a focused detail panel with existing information and actions.
- Camera controls: orbit/rotate, zoom, reset view, and guided focus on a zone; mobile controls must be touch-friendly.
- Day/night and ambient atmosphere are decorative and must not change the meaning of operational status.
- Accessibility mode offers a reduced-motion / static overview and a non-3D list/table route to all controls.

## Technical direction
- Render the scene in an isolated module under the HQ page, preferably using a pinned Three.js release and GLTF assets with explicit licenses.
- Use lightweight, optimized GLB models and animation clips; lazy-load the 3D scene after the authenticated HQ shell is ready.
- Keep the current owner authentication and API calls authoritative. The 3D view is a presentation layer over the same data, not a replacement backend.
- Do not expose privileged API data to guests or put secrets in client-side scene assets.
- Provide a graceful fallback when WebGL is unavailable, the GPU is weak, reduced motion is requested, or model loading fails.
- Respect mobile memory/thermal limits: cap pixel ratio, limit concurrent animation, pause rendering when hidden, and offer a low-detail mode.
- Avoid blocking the main UI thread; use efficient render loops and dispose geometries, materials, textures, and listeners on teardown.
- Keep semantic HTML controls available for keyboard and screen-reader users; canvas-only interactions are insufficient.
- Avoid downloading untrusted model files at runtime. Bundle reviewed assets or use an allowlisted, versioned source.

## Release gates
1. Build a standalone prototype scene with placeholder assets, isolated from the production HQ.
2. Verify load, resize, touch, camera controls, teardown, and no-WebGL fallback.
3. Add licensed character and environment assets; validate file sizes and animation performance.
4. Connect the scene to the existing employee/agent data model; use explicit real status values only.
5. Add selection/detail interactions without changing existing API contracts or owner-only checks.
6. Test desktop and Android mid-range devices, memory, frame pacing, reduced-motion, and accessibility.
7. Integrate into HQ only after the prototype passes; preserve the current dashboard as fallback.
8. Run all repository CI and UI screenshot tests after each integration stage.

## Current implementation — do not overclaim

- `ui/hq.html` remains the owner-only operational dashboard. Its existing user, employee, report, training, oversight, voice, changelog, and account/session controls remain authoritative.
- An isolated immersive stage is now integrated through `ui/hq-immersive.js` and `ui/hq-immersive.css`. It loads the pinned, locally bundled Three.js `0.170.0` module, builds a procedural 3D office, and creates stylized procedural staff characters.
- Staff names and visible role/status details are sourced from the existing employee cards in the HQ DOM. The scene currently caps the 3D character count at 18 for mobile performance; the dashboard still shows the full employee list. The scene is a presentation layer; it does not independently prove that an agent is currently executing a real task.
- Current character motion is procedural idle/work animation. It is **not** a complete library of walking, collaboration, presentation, or motion-capture clips, and it does not use licensed GLB human assets.
- The current controls support pointer orbit/rotation, zoom, reset, and character selection. The accessible employee cards and dashboard controls remain available outside the canvas.
- Three.js `0.170.0` is vendored locally at `ui/three.module.min.js` and loaded from the same origin; the immersive renderer does not require a third-party CDN request. It still requires browser WebGL support. If WebGL is unavailable or initialization fails, the module switches to a static visual fallback and leaves the operational dashboard available.
- The Playwright workflow now creates a temporary owner account on its isolated local test server and captures the authenticated HQ at 360/390/430px. The run at commit `bed16b1` completed with no horizontal overflow, but all three captures reported the **fallback** mode and the message `تعذّر تحميل محرك 3D`. Therefore CI verified the owner route, asset delivery, fallback, and layout — it did **not** verify a successful WebGL render. A real desktop/Android GPU test is still required.

## Remaining release gates

1. Keep the pinned Three.js `0.170.0` module locally bundled, retain `ui/THREE-LICENSE.txt`, and verify the vendored asset whenever the version changes.
2. Verify a successful WebGL render on a supported desktop browser and a mid-range Android device; record the actual browser/GPU and result.
3. Test camera orbit, zoom, reset, character selection, resize, tab visibility, page teardown/back-forward cache, and reduced-motion behavior in a real WebGL session.
4. Review geometry/material/texture disposal and event-listener cleanup for repeated navigation and low-memory devices.
5. If GLB assets or richer animation clips are added, review their licenses, file sizes, loading policy, and mobile performance before bundling.
6. Connect richer task/activity states only to verified backend fields; do not infer live work from decorative animation.
7. Keep the dashboard and employee-card path usable when WebGL, the CDN, or GPU acceleration is unavailable.
8. Run the complete repository CI and the authenticated owner-HQ screenshot workflow after each scene change.
