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

## Current state — do not overclaim
The existing `ui/hq.html` is an owner-only operational dashboard showing user records, employee cards, daily reports, study/training controls, oversight, voice gate, changelog, and account/session security actions. Aurora v3 currently styles that dashboard. It is **not yet a 3D animated headquarters**. The cinematic 3D environment described here is the intended next major HQ implementation, not a feature that already exists.
