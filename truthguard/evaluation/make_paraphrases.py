"""Create a paraphrased copy of the gold questions with Gemma 4 (robustness test set).

The gold questions are generated from the same rule fields the retriever indexes, so their wording matches
almost word for word. This script asks Gemma 4 to rewrite each question the way a real person might phrase it,
replacing the rule name with everyday wording while keeping product names, staff groups, regions and dates.
The model never sees the corpus documents or the answers. Output: corpus/answer_key/paraphrases_gemma4.json

Usage (key from the environment only):  python -m truthguard.evaluation.make_paraphrases
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MODELS = ("gemma-4-26b-a4b-it", "gemma-4-31b-it")
BATCH = 40
PROMPT = (
    "Rewrite each question below the way a real customer or employee would type it into a help desk. "
    "Rules: change the sentence structure and tone (informal, shorter or longer, polite or blunt); replace the "
    "name of the rule with everyday wording or a synonym (for example 'refund request window' could become "
    "'how long do I have to ask for my money back'); KEEP product names, staff groups, locations, regions and any "
    "dates exactly as written; keep the meaning identical; do not answer the question. "
    "Return only a JSON array of objects {\"id\": ..., \"question\": ...}, one per input, same ids.\n\nQuestions:\n")


def call(key: str, model: str, text: str) -> str:
    body = {"contents": [{"parts": [{"text": text}]}], "generationConfig": {"temperature": 0.7, "maxOutputTokens": 8192}}
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=240) as r:
        d = json.loads(r.read().decode())
    parts = d["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()


def paraphrase_batch(key: str, batch: list) -> dict:
    payload = PROMPT + json.dumps([{"id": q["qid"], "question": q["question"]} for q in batch], indent=0)
    for model in MODELS:
        for attempt in range(3):
            try:
                txt = call(key, model, payload)
                m = re.search(r"\[.*\]", txt, re.S)
                items = json.loads(m.group(0))
                return {str(i["id"]): i["question"].strip() for i in items if i.get("question")}
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 504):
                    break
            except Exception:
                pass
            time.sleep(6 * (attempt + 1))
    return {}


def main():
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise SystemExit("set GEMINI_API_KEY first")
    corpus = Path("corpus/answer_key")
    gold = [json.loads(l) for l in (corpus / "gold_questions.jsonl").read_text(encoding="utf-8").splitlines()]
    path = corpus / "paraphrases_gemma4.json"
    out: dict = json.loads(path.read_text(encoding="utf-8"))["paraphrases"] if path.exists() else {}
    todo = [g for g in gold if g["qid"] not in out]          # resume: only the ones still missing
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    with ThreadPoolExecutor(max_workers=3) as ex:
        for res in ex.map(lambda b: paraphrase_batch(key, b), batches):
            out.update(res)
    ids = {g["qid"] for g in gold}
    out = {k: v for k, v in out.items() if k in ids}
    same = sum(out[g["qid"]].strip().lower() == g["question"].strip().lower() for g in gold if g["qid"] in out)
    meta = dict(generator="gemma-4 via Gemini API", questions=len(gold), paraphrased=len(out), identical_to_original=same,
                prompt=PROMPT.split("Questions:")[0].strip())
    (corpus / "paraphrases_gemma4.json").write_text(json.dumps(dict(meta=meta, paraphrases=out), indent=1), encoding="utf-8")
    print(meta["paraphrased"], "of", meta["questions"], "paraphrased;", same, "identical to the original")


if __name__ == "__main__":
    main()
