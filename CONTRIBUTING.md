# Contributing to `flywire-agent`

Contributions are welcome, especially ones that improve scientific rigour, add connectome dataset support, sharpen morphological QC, add verification checks, or extend the benchmark.

## Standards

1. **Stay read-only.** Never add code that modifies public connectome annotations or ChunkedGraph segmentations.
2. **Don't fabricate data.** Keep real biological data, synthetic fixtures, and simulated results clearly separate. Don't invent neuron IDs, citations, or benchmark scores.
3. **Deterministic core first.** New circuit logic has to work deterministically without an LLM and pass the offline tests.
4. **Keep 64-bit IDs lossless.** Always serialise `root_id` and `supervoxel_id` as decimal strings in JSON and Neuroglancer output.
5. **Run the checks before opening a PR:**
   ```bash
   uv run pytest -m "not live"
   uv run ruff check .
   uv run mypy src benchmarks
   ```
