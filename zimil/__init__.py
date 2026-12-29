"""ZiMiL application package (Record 32h Phase-3 restructure).

Root-level modules were grouped by domain into subpackages (core, memory,
brain, providers, voice, knowledge, studio, ops, web). Thin compat shims
remain at the repo root, so legacy `import router_memory` etc. keeps
working; new code imports the canonical zimil.* paths. See STRUCTURE.md.
"""