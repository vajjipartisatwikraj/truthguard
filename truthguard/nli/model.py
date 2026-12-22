"""Natural language inference (NLI): does a passage (premise) entail, contradict or say nothing about a statement (hypothesis)?

Runs locally with a small cross-encoder (default cross-encoder/nli-deberta-v3-xsmall, trained on SNLI and MNLI). No API key,
no quota. Every call returns probabilities for the three labels. Results are cached by (premise, hypothesis).
"""
from __future__ import annotations

import threading
from typing import Iterable, Optional

LABELS = ("contradiction", "entailment", "neutral")


class NLIModel:
    def __init__(self, name: str = "cross-encoder/nli-deberta-v3-xsmall", max_length: int = 384):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self.name, self.max_length, self._torch = name, max_length, torch
        self.tok = AutoTokenizer.from_pretrained(name)
        self.model = AutoModelForSequenceClassification.from_pretrained(name).eval()
        id2label = {int(i): l.lower() for i, l in self.model.config.id2label.items()}
        self.order = [id2label[i] for i in range(len(id2label))]          # e.g. contradiction, entailment, neutral
        self._cache: dict = {}
        self._lock = threading.Lock()
        self.calls = 0

    def predict(self, pairs: Iterable[tuple], batch_size: int = 16) -> list:
        """pairs: (premise, hypothesis). Returns one dict per pair: {contradiction, entailment, neutral, label}."""
        pairs = list(pairs)
        out: list = [None] * len(pairs)
        todo = []
        for i, p in enumerate(pairs):
            hit = self._cache.get(p)
            if hit is not None:
                out[i] = hit
            else:
                todo.append(i)
        for s in range(0, len(todo), batch_size):
            idx = todo[s:s + batch_size]
            enc = self.tok([pairs[i][0] for i in idx], [pairs[i][1] for i in idx], padding=True, truncation=True,
                           max_length=self.max_length, return_tensors="pt")
            with self._lock, self._torch.no_grad():
                probs = self._torch.softmax(self.model(**enc).logits, dim=-1).tolist()
                self.calls += len(idx)
            for i, pr in zip(idx, probs):
                d = {lab: round(float(pr[k]), 4) for k, lab in enumerate(self.order)}
                d["label"] = max(LABELS, key=lambda l: d[l])
                self._cache[pairs[i]] = out[i] = d
        return out

    def one(self, premise: str, hypothesis: str) -> dict:
        return self.predict([(premise, hypothesis)])[0]


_shared: Optional[NLIModel] = None


def get_nli(name: str = "cross-encoder/nli-deberta-v3-xsmall") -> NLIModel:
    global _shared
    if _shared is None or _shared.name != name:
        _shared = NLIModel(name)
    return _shared
