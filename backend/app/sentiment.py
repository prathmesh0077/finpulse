import os
from functools import lru_cache
from threading import Lock

MODEL_ID = "ProsusAI/finbert"
REVISION = os.getenv("FINBERT_REVISION") or "0bc2ac10dda6929bcb1f77ccc43c7ec5c424f031"
DEMO_MODEL = "synthetic:v1"
INFERENCE_LOCK = Lock()


def model_version():
    return DEMO_MODEL if os.getenv("DATA_MODE", "synthetic") == "synthetic" else f"finbert:{REVISION}"


@lru_cache(maxsize=1)
def load_model():
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.set_num_threads(min(4, os.cpu_count() or 1))
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=REVISION)
    model = AutoModelForSequenceClassification.from_pretrained(MODEL_ID, revision=REVISION, use_safetensors=True)
    model.eval()
    return tokenizer, model


def predict(headlines):
    import torch

    with INFERENCE_LOCK, torch.inference_mode():
        tokenizer, model = load_model()
        results = []
        for offset in range(0, len(headlines), 8):
            tokens = tokenizer(
                headlines[offset:offset + 8], padding=True, truncation=True,
                max_length=128, return_tensors="pt",
            )
            probabilities = model(**tokens).logits.softmax(dim=-1).tolist()
            labels = [model.config.id2label[i].lower() for i in range(3)]
            if set(labels) != {"positive", "negative", "neutral"}:
                raise ValueError("Unexpected FinBERT model labels")
            results.extend(dict(zip(labels, row, strict=True)) for row in probabilities)
        return results


def fixture_prediction(headline):
    label = "positive" if "exceeds" in headline else "negative" if "reduces" in headline else "neutral"
    return {key: .84 if key == label else .08 for key in ("positive", "negative", "neutral")}


def summarize_prediction(probs):
    label = max(probs, key=probs.__getitem__)
    return {"label": label, "confidence": probs[label], "score": probs["positive"] - probs["negative"],
            "probabilities": probs}
