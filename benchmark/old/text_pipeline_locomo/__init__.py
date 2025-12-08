"""
Experimental text pipeline for LoCoMo → MOYAN TKG.

This package is intentionally scoped under benchmark/ and must not
modify core modules/memory code. It provides:

- Conversion from raw LoCoMo JSON to fact/preference/task/rule items
- Mapping those items onto MOYAN's graph-friendly MemoryEntry + Edge
- A thin writer to call the live /write API for experiments
"""

