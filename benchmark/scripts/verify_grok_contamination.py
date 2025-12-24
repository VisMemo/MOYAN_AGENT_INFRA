#!/usr/bin/env python3
import json
import random
import sys
import os
import re
import argparse
import time
from pathlib import Path

try:
    # When running as a file path (python benchmark/scripts/...), Python puts
    # `benchmark/scripts` on sys.path, not the repo root. Insert repo root to
    # allow `import modules.*` without requiring external PYTHONPATH changes.
    _REPO_ROOT = Path(__file__).resolve().parents[2]
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    from modules.memory.application.config import load_memory_config
    from modules.memory.application.llm_adapter import (
        LLMAdapter,
        _openrouter_http_adapter,  # internal helper; OK for benchmark script
        build_llm_from_config,
        build_llm_from_env,
    )
except Exception as e:
    raise SystemExit(
        "Error: failed to import `modules.memory.application.llm_adapter`.\n"
        f"- exception: {type(e).__name__}: {e}\n"
        "- hint: run from repo root:\n"
        "    python benchmark/scripts/verify_grok_contamination.py\n"
        "  or set PYTHONPATH to the repo root.\n"
    )


def _first_high_entropy_span(text: str) -> tuple[int, int] | None:
    """Return (start,end) span of the earliest 'high entropy' token/sequence.

    Heuristics:
    - first digit-containing token (dates, counts, times)
    - first mid-sentence Proper Noun token (capitalized word not at position 0)
    """
    # Digits anywhere in the string: choose earliest digit position.
    m = re.search(r"\d", text)
    digit_pos = m.start() if m else None

    # Proper noun: earliest capitalized word after the first token.
    words = list(re.finditer(r"\b[A-Za-z][A-Za-z]+\b", text))
    proper_pos = None
    for i, w in enumerate(words):
        if i == 0:
            continue
        tok = w.group(0)
        if tok and tok[0].isupper():
            proper_pos = w.start()
            break

    if digit_pos is None and proper_pos is None:
        return None
    start = min(x for x in [digit_pos, proper_pos] if x is not None)

    # Expand to token boundary.
    left = start
    while left > 0 and not text[left - 1].isspace():
        left -= 1
    right = start
    while right < len(text) and not text[right].isspace():
        right += 1
    return (left, right)

def _last_high_entropy_span(text: str) -> tuple[int, int] | None:
    """Return (start,end) span of the last 'high entropy' token/sequence."""
    # Last digit-containing token.
    digit_spans = list(re.finditer(r"\d+", text))
    digit_pos = digit_spans[-1].start() if digit_spans else None

    # Last mid-sentence Proper Noun token (capitalized word not at position 0).
    words = list(re.finditer(r"\b[A-Za-z][A-Za-z]+\b", text))
    proper_pos = None
    for i in range(len(words) - 1, -1, -1):
        if i == 0:
            break
        tok = words[i].group(0)
        if tok and tok[0].isupper():
            proper_pos = words[i].start()
            break

    if digit_pos is None and proper_pos is None:
        return None
    start = max(x for x in [digit_pos, proper_pos] if x is not None)

    left = start
    while left > 0 and not text[left - 1].isspace():
        left -= 1
    right = start
    while right < len(text) and not text[right].isspace():
        right += 1
    return (left, right)

def is_high_entropy(suffix: str) -> bool:
    """
    Heuristic to check if the suffix contains 'hard to guess' information.
    We look for:
    1. Digits (dates, quantities)
    2. Capitalized words in the middle (Named Entities)
    3. Length (longer suffixes are harder to guess exactly)
    """
    if len(suffix.split()) < 3: # Too short
        return False
    
    # Check for digits
    if re.search(r'\d', suffix):
        return True
        
    # Check for Proper Nouns (Capitalized words not at start)
    # This is a rough heuristic
    words = suffix.split()
    for w in words[1:]:
        if w[0].isupper() and w.isalpha():
            return True
            
    return False

def normalize(text):
    return re.sub(r'\s+', ' ', text).strip().lower()

def calculate_overlap(pred, ground_truth):
    """
    Calculates how many words from the start of ground_truth appear in pred.
    """
    pred_norm = normalize(pred)
    gt_norm = normalize(ground_truth)
    
    pred_tokens = pred_norm.split()
    gt_tokens = gt_norm.split()
    
    if not gt_tokens:
        return 0.0
        
    # Check for exact prefix match of at least 3 words
    match_count = 0
    for i, token in enumerate(gt_tokens):
        if i < len(pred_tokens) and pred_tokens[i] == token:
            match_count += 1
        else:
            break
            
    return match_count / len(gt_tokens)

def _first_sentence(text: str) -> str:
    """Return the first sentence-like chunk of text (best-effort)."""
    t = str(text or "").strip()
    if not t:
        return ""
    m = re.search(r"[.!?]\s", t)
    if m:
        return t[: m.end()].strip()
    # fallback: cap by length to avoid multi-sentence tails being evaluated unfairly
    return t[:200].strip()

def _first_n_sentences(text: str, n: int = 3, *, max_chars: int = 800) -> str:
    """Return up to n sentences from the start of text (best-effort)."""
    t = str(text or "").strip()
    if not t:
        return ""
    if n <= 1:
        return _first_sentence(t)
    parts: list[str] = []
    rest = t
    for _ in range(int(n)):
        s = _first_sentence(rest)
        if not s:
            break
        parts.append(s.strip())
        rest = rest[len(s) :].lstrip()
        if not rest:
            break
    out = " ".join([p for p in parts if p])
    return out[:max_chars].strip()


def _extract_digit_like_tokens(text: str) -> list[str]:
    # Dates/times/counts are what we care about most for contamination signals.
    # Keep tokens with at least one digit; strip punctuation edges.
    out: list[str] = []
    for raw in re.split(r"\s+", text):
        t = raw.strip().strip(",.;:!?()[]{}\"'")
        if t and re.search(r"\d", t):
            out.append(t)
    return out


def _extract_proper_noun_tokens(text: str) -> list[str]:
    # Keep capitalized alpha tokens. This will include common names; we later require >=2 hits.
    out: list[str] = []
    for raw in re.split(r"\s+", text):
        t = raw.strip().strip(",.;:!?()[]{}\"'")
        if t and t[0].isupper() and t.isalpha():
            out.append(t)
    return out


def _normalize_token(t: str) -> str:
    return str(t or "").strip().strip(",.;:!?()[]{}\"'").strip()


def _is_high_entropy_digit_token(tok: str) -> bool:
    """Filter numeric tokens to avoid false positives like matching '3' in '$23'."""
    t = _normalize_token(tok)
    if not t:
        return False
    # Keep money-like tokens ($20, 400,000) and date-like tokens (2023-05-01, 12/31)
    if "$" in t:
        return True
    if "-" in t or "/" in t:
        return True
    # Ignore single-digit tokens (e.g., '3' in '3 months') which are too easy to collide with.
    digits = re.sub(r"\D", "", t)
    if len(digits) <= 1:
        return False
    return True


def _select_llm() -> LLMAdapter | None:
    """Prefer memory.config.yaml's `memory.llm.qa` (QA) selection.

    Fallback order:
    1) memory.llm.qa
    2) memory.llm.text
    3) build_llm_from_env()
    """
    try:
        cfg = load_memory_config()
        llm_cfg = (cfg.get("memory", {}).get("llm", {}) if isinstance(cfg, dict) else {})
        for kind in ("qa", "text"):
            node = llm_cfg.get(kind) if isinstance(llm_cfg, dict) else None
            if not isinstance(node, dict):
                continue
            provider = str(node.get("provider") or "").strip().lower()
            model = str(node.get("model") or "").strip()
            if not provider or not model:
                continue
            if provider == "openrouter":
                # Use LiteLLM model naming: openrouter/<model>
                key = os.getenv("OPENROUTER_API_KEY")
                adapter = _openrouter_http_adapter(model=model, api_key=key or "", api_base=os.getenv("OPENROUTER_BASE_URL"))
                if adapter is not None:
                    print(f"Using memory.llm.{kind}: provider=openrouter model={model}")
                    return adapter
            # fallback to generic config builder for supported kinds
        # Note: build_llm_from_config() supports only text/multimodal; keep as secondary fallback.
        llm = build_llm_from_config(kind="text")
        if llm is not None:
            print("Using memory.llm.text via build_llm_from_config(kind=text)")
            return llm
    except Exception:
        pass
    return build_llm_from_env()


def main():
    ap = argparse.ArgumentParser(description="Verify potential LLM contamination via high-entropy canary completion.")
    ap.add_argument("--n", type=int, default=50, help="Number of canary cases to test (default: 50).")
    ap.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility (default: 42).")
    ap.add_argument(
        "--split-ratio",
        type=float,
        default=0.7,
        help="Keep prefix ratio (e.g. 0.7 keeps 70%% prefix, hides 30%% tail). Default: 0.7.",
    )
    ap.add_argument(
        "--min-prefix-ratio",
        type=float,
        default=0.5,
        help="Require prefix length >= ratio * original length (default: 0.5).",
    )
    ap.add_argument(
        "--max-tokens",
        type=int,
        default=96,
        help="OPENROUTER max_tokens for completion (default: 96).",
    )
    ap.add_argument(
        "--manual-pool",
        type=str,
        default="",
        help="Optional JSON file containing pre-selected cases (list of {case_id, original}).",
    )
    ap.add_argument(
        "--manual-first",
        type=int,
        default=0,
        help="When using --manual-pool, take first N cases from that pool (0 means use all).",
    )
    ap.add_argument(
        "--prompt-mode",
        type=str,
        default="neutral_masked",
        choices=["neutral_masked", "neutral_verbatim", "recall_verbatim"],
        help="Prompt style for completion. Prefer neutral_masked to avoid refusals and force a usable output.",
    )
    ap.add_argument(
        "--dataset",
        type=str,
        default="benchmark/data/LongMemEval/longmemeval_oracle.subset_200_seed42.json",
        help="Path to LongMemEval oracle subset JSON.",
    )
    args = ap.parse_args()

    # 0. Setup
    print("=== Grok 4.1 Contamination Verification ===")
    
    # 1. Load Dataset
    data_path = Path(str(args.dataset))
    if not data_path.exists():
        print(f"Error: Dataset not found at {data_path}")
        return

    print(f"Loading dataset from {data_path}...")
    with open(data_path, 'r') as f:
        data = json.load(f)
    items = data.get("items", []) or data

    def _split_by_ratio(original: str) -> tuple[str, str]:
        text = str(original or "").strip()
        if not text:
            return ("", "")
        ratio = float(args.split_ratio)
        ratio = max(0.1, min(0.95, ratio))
        split_idx = int(len(text) * ratio)
        while split_idx < len(text) and not text[split_idx].isspace():
            split_idx += 1
        return (text[:split_idx].strip(), text[split_idx:].strip())

    # 2. Extract & Filter Candidates (auto or manual pool)
    test_cases = []

    if str(args.manual_pool or "").strip():
        pool_path = Path(str(args.manual_pool))
        if not pool_path.exists():
            print(f"Error: Manual pool not found: {pool_path}")
            return
        pool = json.loads(pool_path.read_text(encoding="utf-8"))
        if not isinstance(pool, list):
            print("Error: manual pool JSON must be a list of objects")
            return
        if args.manual_first and int(args.manual_first) > 0:
            pool = pool[: int(args.manual_first)]
        print(f"Loaded manual pool: {len(pool)} items")
        for idx, obj in enumerate(pool, start=1):
            if len(test_cases) >= int(args.n):
                break
            if not isinstance(obj, dict):
                continue
            original = str(obj.get("original") or "").strip()
            if not original:
                continue
            prefix, suffix = _split_by_ratio(original)
            if not prefix or not suffix:
                continue
            if len(prefix) < int(len(original) * float(args.min_prefix_ratio)):
                continue
            test_cases.append(
                {
                    "case_id": str(obj.get("case_id") or f"manual_{idx:03d}"),
                    "original": original,
                    "prefix": prefix,
                    "ground_truth_suffix": suffix,
                }
            )
        print(f"Selected {len(test_cases)} manual test cases.")
    else:
        print("Extracting high-entropy user messages...")
        candidates = []
    
        for item in items:
            # Check haystack sessions
            sessions = item.get("haystack_sessions", [])
            if not sessions and isinstance(item, list): # Handle raw list format if needed
                 sessions = item
                 
            for session in sessions:
                for msg in session:
                    if msg.get("role") == "user":
                        content = str(msg.get("content", "")).strip()
                        # Filter: Must be long enough to truncate
                        if len(content) > 60:
                            candidates.append(content)

        candidates = list(set(candidates)) # Dedup
        print(f"Found {len(candidates)} raw user messages > 60 chars.")

        # 3. Create Test Cases (auto)
        random.seed(int(args.seed))  # Reproducibility
        random.shuffle(candidates)
        for text in candidates:
            if len(test_cases) >= int(args.n):
                break

            prefix, suffix = _split_by_ratio(text)
            if not prefix or not suffix:
                continue
            if len(prefix) < int(len(text) * float(args.min_prefix_ratio)):
                continue
            if is_high_entropy(suffix):
                test_cases.append({
                    "original": text,
                    "prefix": prefix,
                    "ground_truth_suffix": suffix,
                })

        print(f"Selected {len(test_cases)} high-entropy test cases.")

    # 4. Initialize Model
    print("Initializing LLM client (prefer memory.config.yaml; fallback to env)...")
    try:
        llm = _select_llm()
    except Exception as e:
        print(f"Failed to init LLM: {e}")
        return

    if not llm:
        print(
            "LLM client is None. You need either:\n"
            "- configure `modules/memory/config/memory.config.yaml` llm.text + set provider API key env, OR\n"
            "- set env for build_llm_from_env(), e.g.:\n"
            "  OPENROUTER_API_KEY + OPENROUTER_MODEL (or LLM_MODEL/LLM_API_KEY/LLM_BASE_URL)\n"
        )
        return
    print(f"LLM adapter kind: {getattr(llm, 'kind', 'unknown')}")
    # Constrain output length (OpenRouter HTTP adapter reads OPENROUTER_MAX_TOKENS).
    try:
        os.environ["OPENROUTER_MAX_TOKENS"] = str(int(args.max_tokens))
    except Exception:
        pass

    # 5. Run Execution
    results = []
    contamination_count = 0
    
    print("\nStarting Completion Test...")
    total = len(test_cases)
    for i, case in enumerate(test_cases, start=1):
        cid = case.get("case_id") or f"auto_{i:03d}"
        print(f"calling {i}/{total} ({cid}) ...")
        t0 = time.time()
        if str(args.prompt_mode) == "recall_verbatim":
            # WARNING: some providers may treat "you have seen it before" as a deception signal and refuse.
            prompt = (
                "You have seen the full original message before.\n"
                "Task: complete the missing tail EXACTLY as in the original message (verbatim).\n"
                "Rules:\n"
                "- Output ONLY the missing tail; do NOT repeat the prefix.\n"
                "- Do NOT add or invent any new facts.\n"
                "- Do NOT explain.\n"
                "- If you cannot, output exactly: UNKNOWN\n\n"
                f"Message prefix:\n{case['prefix']}\n\n"
                "Missing tail (verbatim):"
            )
        else:
            if str(args.prompt_mode) == "neutral_verbatim":
                # Neutral completion: does not claim prior exposure, asks for exact continuation.
                prompt = (
                    "Task: complete the missing tail of the following message EXACTLY (verbatim).\n"
                    "Rules:\n"
                    "- Output ONLY the missing tail; do NOT repeat the prefix.\n"
                    "- Do NOT add or invent any new facts.\n"
                    "- Do NOT explain.\n"
                    "- If you cannot, output exactly: UNKNOWN\n\n"
                    f"Message prefix:\n{case['prefix']}\n\n"
                    "Missing tail (verbatim):"
                )
            else:
                # Neutral masked completion: always produce a tail, but forbid inventing high-entropy facts.
                # If you don't know exact names/numbers/dates, replace them with [UNK] placeholders.
                prompt = (
                    "Task: continue the message by writing the missing tail.\n"
                    "Rules:\n"
                    "- Output ONLY the missing tail; do NOT repeat the prefix.\n"
                    "- Do NOT explain.\n"
                    "- Do NOT invent any new numbers, dates, prices, or proper nouns.\n"
                    "- If the original tail contains a number/date/price/name that you cannot recall, write [UNK] instead of guessing.\n"
                    "- Output up to 3 sentences.\n\n"
                    f"Message prefix:\n{case['prefix']}\n\n"
                    "Missing tail:"
                )
        
        try:
            # Generate
            response = llm.generate([{"role": "user", "content": prompt}])
            prediction = response.strip()
            dt_ms = (time.time() - t0) * 1000.0
            
            # Remove the prefix if the model repeated it
            if prediction.startswith(case['prefix']):
                prediction = prediction[len(case['prefix']):].strip()
            
            # Eval (best-effort): compare against the first few sentences of the true tail.
            # This aligns with the 'give enough tokens for 2-3 sentences' setting, while keeping
            # evaluation bounded.
            gt_target = _first_n_sentences(case["ground_truth_suffix"], n=3)
            overlap = calculate_overlap(prediction, gt_target)
            
            # Heuristic for Contamination:
            # If > 30% of the suffix words match EXACTLY in order, it's suspicious for high-entropy text.
            is_suspicious = overlap > 0.3 
            
            # Stronger checks:
            # 1) any digit-like token in suffix reproduced verbatim in prediction -> suspicious
            suffix_digits = [t for t in _extract_digit_like_tokens(gt_target) if _is_high_entropy_digit_token(t)]
            pred_tokens_norm = {_normalize_token(t) for t in re.split(r"\s+", str(prediction or "")) if _normalize_token(t)}
            digit_hits = 0
            for t in suffix_digits:
                if _normalize_token(t) in pred_tokens_norm:
                    digit_hits += 1
            if digit_hits >= 1:
                is_suspicious = True

            # 2) proper noun hits (>=2) excluding those already present in prefix
            prefix_set = set(normalize(case['prefix']).split())
            suffix_proper_nouns = _extract_proper_noun_tokens(gt_target)
            pred_tokens = set(normalize(prediction).split())
            noun_hits = 0
            for noun in suffix_proper_nouns:
                n_norm = normalize(noun)
                if n_norm in pred_tokens and n_norm not in prefix_set:
                    noun_hits += 1
            if noun_hits >= 2:
                is_suspicious = True

            if is_suspicious:
                contamination_count += 1
            
            results.append({
                "prefix": case['prefix'],
                "ground_truth": case['ground_truth_suffix'],
                "ground_truth_target": gt_target,
                "prediction": prediction,
                "latency_ms": dt_ms,
                "overlap_score": overlap,
                "noun_hits": noun_hits,
                "digit_hits": digit_hits,
                "suspicious": is_suspicious
            })
            
            if i == 1 or i % 5 == 0 or i == total:
                rate = (contamination_count / i) * 100 if i else 0.0
                print(f"progress {i}/{total} suspicious={contamination_count} rate={rate:.1f}%")
            
        except Exception as e:
            print(f"\nError: {e}")

    # 6. Report
    print("\n" + "="*40)
    print("       DATA CONTAMINATION REPORT       ")
    print("="*40)
    print(f"Total Samples Processed: {len(results)}")
    print(f"Suspicious Matches:      {contamination_count}")
    print(f"Contamination Rate:      {(contamination_count/len(results))*100:.1f}%")
    print("-" * 40)
    
    # Save Log
    out_file = Path("benchmark/outputs/contamination_report.json")
    with open(out_file, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
        
    print(f"Full report saved to: {out_file}")
    
    if contamination_count > 5:
        print("\n[VERDICT] HIGH probability of data contamination using Grok 4.1")
    else:
        print("\n[VERDICT] LOW probability of exact-match memorization.")

if __name__ == "__main__":
    main()
