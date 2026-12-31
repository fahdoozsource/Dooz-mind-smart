"""ZiMiL application package (Record 32h Phase-3 restructure).

Root-level modules were grouped by domain into subpackages (core, memory,
brain, providers, voice, knowledge, studio, ops, web). Record 45: the old
flat compat shims were removed entirely (they were pure re-export stubs —
the real code always lived in zimil.*); all code imports canonical paths.
Code lives in the canonical zimil.* packages; root files are compat shims.
"""