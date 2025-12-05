# Test Failure Analysis (2026-01-xx)

## Summary
37 tests failed, 117 passed. Failures fall into 4 categories:

## Category 1: Missing `set_routing_headers()` Method (MUST FIX)
**Root Cause**: Local changes added `adapter.set_routing_headers()` call in `pipeline_steps.py:2913`, but test mocks/stubs don't implement it.

**Affected Tests** (13 tests):
- `test_step_write_memory_extra_edges.py::test_extra_edges_are_built_before_merge` - `CaptureAdapter`
- `test_graph_v0_event_place_ingestion.py::test_graph_ingestion_builds_events_places_and_edges` - `_MemoryAdapterStub`
- `test_llm_merge_decider_pipeline.py::test_llm_decider_suggestions_applied_and_update_sent` - `DummyMemAdapter`
- `test_pipeline_applied_versions.py::test_step_write_memory_records_applied_versions` - `DummyAdapter`
- `test_pipeline_auto_apply_update.py::test_auto_apply_update_folds_and_updates` - `FakeAdapter`
- `test_step_write_memory_semantics.py::test_step_write_memory_prefers_llm_semantics_over_fallback` - `CaptureAdapter`

**Fix**: Add `set_routing_headers(self, headers)` method to all test adapter classes (can be no-op: `pass`).

**Status**: ✅ **OK TO FAIL NOW** - Easy fix, but needs systematic update of all mocks.

---

## Category 2: Async Test Setup Issues (MUST FIX)
**Root Cause**: Tests use `asyncio.get_event_loop().run_until_complete()` or `asyncio.run()` without proper async test configuration.

**Affected Tests** (10 tests):
- `test_thumbnails_and_aggregated_clip.py::test_thumbnails_and_segment_clip_vector_written`
- `test_voice_face_cooccurrence.py::test_voice_face_cooccurrence_generates_character_mapping`
- `test_pipeline_existing_index_backfill.py::test_step_write_memory_builds_existing_index_and_backfills_source`
- `test_step_audio_backfill_voice.py::test_step_audio_backfills_voice_metadata`
- `test_orchestrator_logging.py::test_orchestrator_step_error_logging`
- `test_write_memory_with_vectors.py::test_step_write_memory_attaches_vectors` (pytest-asyncio missing)
- `test_mapper_vectors_passthrough.py::test_vectors_passthrough_image_and_audio` (pytest-asyncio missing)
- `test_semantic_batched_timeline.py::test_batched_timeline_maps_to_semantic_objects` (pytest-asyncio missing)
- `test_episodic_text_fill_from_structured_sem.py::test_episodic_contents_filled_from_structured_semantic` (pytest-asyncio missing)
- `test_occurs_at_built_for_episodic.py::test_occurs_at_built_for_episodic` (pytest-asyncio missing)

**Fix**: 
1. Install `pytest-asyncio`: `uv add --dev pytest-asyncio`
2. Add `@pytest.mark.asyncio` decorator to async test functions
3. Replace `asyncio.get_event_loop().run_until_complete()` with `await` in async tests

**Status**: ✅ **OK TO FAIL NOW** - Infrastructure issue, not code logic.

---

## Category 3: RTX 5070 CUDA Compatibility (EXPECTED TO FAIL)
**Root Cause**: PyTorch doesn't fully support RTX 5070 (sm_120) yet. CUDA kernel errors occur.

**Affected Tests** (1 test, but may affect others indirectly):
- `test_objects_semantic_describes.py::test_objects_semantic_nodes_and_describes_edges`
- Indirectly: Any test that loads YOLO/CLIP models (vision pipeline tests)

**Error**: `RuntimeError: CUDA error: no kernel image is available for execution on the device`

**Fix**: None until PyTorch Nightly with sm_120 support is available. Tests should skip on RTX 5070 or use CPU fallback.

**Status**: ✅ **OK TO FAIL NOW** - Hardware limitation, not code bug.

---

## Category 4: Legitimate Test Failures (NEEDS INVESTIGATION)

### 4.1 Assertion Failures (7 tests)
- `test_e2e_multimodal_pipeline.py::test_e2e_multimodal_semantic_and_write` - `assert False is True`
- `test_image_hash_utils.py::test_average_hash_and_distance` - `assert 0 > 5` (hash distance calculation)
- `test_cooccurs_hot_reload.py::test_hot_reload_cooccurs_params` - `assert 3 == 1` (config hot-reload)
- `test_step_slice_streaming.py::test_step_slice_applies_dedup_and_cap` - `assert 150 < 150` (cap logic)
- `test_objects_semantic_describes.py::test_objects_semantic_nodes_and_describes_edges` - `assert 'sofa' in ['couch']` (semantic normalization)
- `test_videograph_image_audio_embedding.py::test_mapper_image_and_audio_vectors_generated_when_missing` - `assert (False)` (embedding generation)

**Status**: ⚠️ **NEEDS INVESTIGATION** - May be bugs or test expectations need updating.

### 4.2 Attribute/Import Errors (3 tests)
- `test_asr_adaptive.py::test_asr_adaptive_hybrid` - `AttributeError: module 'modules.memorization_agent.ops.voice_processing' has no attribute 'as...'`
- `test_face_cluster_min_size_config.py::test_cluster_min_size_from_processing_config` - `AttributeError: 'types.SimpleNamespace' object has no attribute 'cluster_face'`
- `test_config_profiles_and_validation.py::test_profiles_are_valid` - `AssertionError: prod profile invalid: ['unknown_key: pipeline.semantic', ...]`

**Status**: ⚠️ **NEEDS INVESTIGATION** - Code changes may have broken these.

### 4.3 LLM Provider Test Failures (13 tests)
Multiple failures in `test_llm_provider_*.py`:
- `test_llm_provider_allowed_tags.py::test_equivalence_pairs_not_in_allowed_tags_are_dropped` - AssertionError
- `test_llm_provider_config_toggles.py::test_attach_frames_configured_over_env` - `assert 0 == 3`
- `test_llm_provider_media_attach.py::test_media_attachments_injected_when_enabled` - `assert 0 == 2`
- `test_llm_provider_param_limits.py::test_param_limits_for_samples_and_length` - AssertionError
- `test_llm_provider_prompt_profile.py::test_prompt_profile_*` (3 tests) - Profile strings not in output
- `test_llm_provider_prompt_tag_stats.py::test_prompt_contains_tag_stats_and_order` - `assert 'tag_stats={' in [...]`
- `test_llm_provider_samples_order_limit.py::test_samples_are_time_sorted_and_limited` - `AttributeError: 'list' object has no attribute 'find'`
- `test_llm_provider_samples_order_without_ts_stable.py::test_samples_without_ts_are_stably_sorted_by_nid` - `AttributeError: 'list' object has no attribute 'find'`
- `test_llm_provider_schema.py::test_m3style_provider_validate_structured_normalizes_and_filters` - AssertionError
- `test_llm_provider_text_denoise.py::test_denoise_and_truncate_in_prompt` - `AttributeError: 'list' object has no attribute 'find'`

**Status**: ⚠️ **NEEDS INVESTIGATION** - LLM provider changes may have broken these. Some look like API changes (list vs string).

---

## Recommended Action Plan

### Phase 1: Quick Wins (Can fix immediately)
1. **Add `set_routing_headers()` to all test adapters** (30 min)
   - Create a base test adapter class with the method
   - Or add `def set_routing_headers(self, headers): pass` to each mock

2. **Fix async test setup** (1 hour)
   - Install `pytest-asyncio`
   - Add `@pytest.mark.asyncio` to async tests
   - Fix event loop usage

### Phase 2: Investigation (2-4 hours)
3. **Investigate LLM provider failures** - Check if API changed (list vs string)
4. **Investigate assertion failures** - Review if Graph v1 changes broke expectations
5. **Fix attribute errors** - Check if refactoring broke imports

### Phase 3: Hardware (Defer)
6. **Skip CUDA tests on RTX 5070** - Add hardware detection and skip decorator

---

## Test Adapter Fix Template

```python
class YourTestAdapter:
    # ... existing methods ...
    
    def set_routing_headers(self, headers):
        """No-op for tests."""
        pass
```

Or create a base class:

```python
class BaseTestAdapter:
    def set_routing_headers(self, headers):
        pass
    
    async def write(self, entries, edges):
        return {"version": "v1", "count": len(entries)}
    
    async def link(self, *args, **kwargs):
        return {"ok": True}
    
    async def update(self, *args, **kwargs):
        return {"version": "v2"}
```

