#!/usr/bin/env python3
"""Offline comparison of a local LoRA adapter against its unchanged base model."""
from __future__ import annotations
import argparse, json, math, re, sys
from pathlib import Path
from typing import Any

def read_rows(path: Path) -> list[tuple[str, str]]:
    rows = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        item: Any = json.loads(line)
        messages = item.get("messages") if isinstance(item, dict) else None
        if not isinstance(messages, list) or len(messages) != 2:
            raise ValueError(f"Line {line_no}: expected user/assistant pair.")
        if messages[0].get("role") != "user" or messages[1].get("role") != "assistant":
            raise ValueError(f"Line {line_no}: invalid roles.")
        prompt, answer = messages[0].get("content"), messages[1].get("content")
        if not isinstance(prompt, str) or not isinstance(answer, str) or not prompt.strip() or not answer.strip():
            raise ValueError(f"Line {line_no}: prompt and answer must be non-empty text.")
        rows.append((prompt.strip(), answer.strip()))
    if len(rows) < 4:
        raise ValueError("At least four holdout examples are required.")
    return rows

def normalize(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())

def token_f1(prediction: str, expected: str) -> float:
    predicted, target = normalize(prediction), normalize(expected)
    if not predicted or not target:
        return 0.0
    from collections import Counter
    overlap = sum((Counter(predicted) & Counter(target)).values())
    if not overlap:
        return 0.0
    precision, recall = overlap / len(predicted), overlap / len(target)
    return 2 * precision * recall / (precision + recall)

def evaluate_model(model_path: Path, adapter_path: Path | None, rows: list[tuple[str, str]], max_new_tokens: int) -> dict[str, Any]:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from peft import PeftModel

    tokenizer = AutoTokenizer.from_pretrained(str(model_path), local_files_only=True, trust_remote_code=False)
    model = AutoModelForCausalLM.from_pretrained(
        str(model_path), local_files_only=True, trust_remote_code=False, torch_dtype="auto"
    )
    if adapter_path is not None:
        model = PeftModel.from_pretrained(model, str(adapter_path))
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    model.eval()
    scores, exact = [], 0
    for prompt, expected in rows:
        messages = [{"role": "user", "content": prompt}]
        if getattr(tokenizer, "chat_template", None):
            encoded = tokenizer.apply_chat_template(
                messages, tokenize=True, add_generation_prompt=True, return_tensors="pt"
            )
            input_ids = encoded.to(device)
            attention = torch.ones_like(input_ids)
        else:
            encoded = tokenizer(f"User: {prompt}\nAssistant:", return_tensors="pt")
            input_ids = encoded["input_ids"].to(device)
            attention = encoded["attention_mask"].to(device)
        with torch.inference_mode():
            output = model.generate(
                input_ids=input_ids, attention_mask=attention,
                max_new_tokens=max_new_tokens, do_sample=False,
                pad_token_id=tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id,
                eos_token_id=tokenizer.eos_token_id,
            )
        generated = tokenizer.decode(output[0][input_ids.shape[1]:], skip_special_tokens=True).strip()
        scores.append(token_f1(generated, expected))
        if " ".join(normalize(generated)) == " ".join(normalize(expected)):
            exact += 1
    del model
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return {
        "token_f1": sum(scores) / len(scores),
        "exact_match_rate": exact / len(rows),
        "examples": len(rows),
    }

def main() -> int:
    parser = argparse.ArgumentParser(description="Compare base and candidate Gast brain on a local holdout set.")
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--adapter", required=True, type=Path)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-new-tokens", type=int, default=128)
    args = parser.parse_args()
    try:
        model = args.model.expanduser().resolve(strict=True)
        adapter = args.adapter.expanduser().resolve(strict=True)
        rows = read_rows(args.data.expanduser().resolve(strict=True))
        if not model.is_dir() or not adapter.is_dir():
            raise ValueError("Base model and adapter must be existing local directories.")
        if not 8 <= args.max_new_tokens <= 512:
            raise ValueError("max-new-tokens must be between 8 and 512.")
        baseline = evaluate_model(model, None, rows, args.max_new_tokens)
        candidate = evaluate_model(model, adapter, rows, args.max_new_tokens)
        delta = candidate["token_f1"] - baseline["token_f1"]
        # A small tolerance avoids rejecting on minor generation variance.
        passed = math.isfinite(candidate["token_f1"]) and candidate["token_f1"] >= 0.05 and delta >= -0.02
        result = {
            "baseline_score": round(baseline["token_f1"], 6),
            "candidate_score": round(candidate["token_f1"], 6),
            "delta": round(delta, 6),
            "baseline_exact_match_rate": round(baseline["exact_match_rate"], 6),
            "candidate_exact_match_rate": round(candidate["exact_match_rate"], 6),
            "examples": len(rows),
            "passed": passed,
            "metric": "normalized token F1 against captured holdout answers",
            "limitations": [
                "Conversation answers are not verified ground truth.",
                "Token overlap does not measure factuality, reasoning, instruction hierarchy, or safety.",
                "A passing score is a screening gate, not proof that the adapter is better."
            ]
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, indent=2))
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
