from __future__ import annotations

from benchmark.suites.locomo.official_protocol import build_official_prompt, postprocess_prediction


def test_prompt_uses_moyan_system_prompt_with_time_appendix() -> None:
    prompt = build_official_prompt(
        query_id="conv-26_q1",
        question="When did I visit Hawaii?",
        ground_truth="May 7",
        category=2,
        evidence_details=[{"event_id": "conv-26_D1_1", "text": "I visited Hawaii last week.", "timestamp": "2023-05-14", "source": "E_vec"}],
        evidence_limit=5,
    )
    assert "You are a QA assistant for a temporal memory system." in prompt.system_prompt
    assert "Time handling instructions:" in prompt.system_prompt
    assert "resolve them against the evidence timestamp" in prompt.system_prompt
    assert "Question: When did I visit Hawaii?" in prompt.user_prompt
    assert "Task type: L2" in prompt.user_prompt
    assert "Evidence from memory" in prompt.user_prompt
    assert "[1] 2023-05-14 (Original dialogue): I visited Hawaii last week." in prompt.user_prompt


def test_prompt_can_build_memos_short_answer_style() -> None:
    prompt = build_official_prompt(
        query_id="conv-26_q1",
        question="When did I visit Hawaii?",
        ground_truth="May 7",
        category=2,
        evidence_details=[{"event_id": "conv-26_D1_1", "text": "I visited Hawaii last week.", "timestamp": "2023-05-14", "source": "E_vec"}],
        evidence_limit=5,
        prompt_style="memos",
    )
    assert prompt.system_prompt == ""
    assert "You are a knowledgeable and helpful AI assistant." in prompt.user_prompt
    assert "The answer must be brief (under 5-6 words)" in prompt.user_prompt
    assert "Question: When did I visit Hawaii?" in prompt.user_prompt
    assert "[1] 2023-05-14 (Original dialogue): I visited Hawaii last week." in prompt.user_prompt


def test_prompt_can_build_ever_memos_cot_style() -> None:
    prompt = build_official_prompt(
        query_id="conv-26_q1",
        question="When did I visit Hawaii?",
        ground_truth="May 7",
        category=2,
        evidence_details=[{"event_id": "conv-26_D1_1", "text": "I visited Hawaii last week.", "timestamp": "2023-05-14", "source": "E_vec"}],
        evidence_limit=5,
        prompt_style="ever_memos",
    )
    assert prompt.system_prompt == ""
    assert "You are an intelligent memory assistant" in prompt.user_prompt
    assert "## STEP 1: RELEVANT MEMORIES EXTRACTION" in prompt.user_prompt
    assert "## FINAL ANSWER:" in prompt.user_prompt
    assert "Now, follow the Chain-of-Thought process above to answer the question:" in prompt.user_prompt
    assert "[1] 2023-05-14 (Original dialogue): I visited Hawaii last week." in prompt.user_prompt


def test_prompt_keeps_plain_category5_question_without_option_mapping() -> None:
    prompt = build_official_prompt(
        query_id="conv-26_q2",
        question="Did I mention a cat?",
        ground_truth="A cat",
        category=5,
        evidence_details=[{"event_id": "conv-26_D1_2", "text": "We talked about dogs.", "timestamp": "2023-05-14", "source": "E_vec"}],
        evidence_limit=5,
    )
    assert prompt.answer_key is None
    assert "Select the correct answer" not in prompt.user_prompt
    assert "Did I mention a cat?" in prompt.user_prompt
    assert postprocess_prediction("(a)", category=5, answer_key=prompt.answer_key) == ""


def test_context_rendering_distinguishes_summary_from_dialogue() -> None:
    prompt = build_official_prompt(
        query_id="conv-26_q3",
        question="What happened?",
        ground_truth="A picnic",
        category=4,
        evidence_details=[
            {"event_id": "conv-26_D3_11", "text": "Caroline: We met up last week.", "timestamp": "2023-06-09", "source": "E_vec"},
            {"event_id": "conv-26_D3_3", "text": "Caroline gave a talk at a school event.", "timestamp": "2023-06-09", "source": "E_event_vec"},
        ],
        evidence_limit=5,
        prompt_style="memos",
    )
    assert "[1] 2023-06-09 (Original dialogue): Caroline: We met up last week." in prompt.user_prompt
    assert "[2] 2023-06-09 (Event summary): Caroline gave a talk at a school event." in prompt.user_prompt
