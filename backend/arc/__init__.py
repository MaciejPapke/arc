"""Arc backend package.

Deterministic parametric geometry engine + FastAPI shell.

The engine owns every coordinate. The LLM only ever emits *decisions* (intents,
quantities, high-level dimensions); the engine resolves geometry from the schema.
"""
