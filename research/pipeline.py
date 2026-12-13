"""Train a local baseline and evaluate both models on a separate benchmark."""
import argparse
import csv
import hashlib
import json
import os
import re
import resource
import subprocess
import sys
import time
from pathlib import Path

import joblib
import numpy as np
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score, log_loss
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from threadpoolctl import threadpool_limits

LABELS = ["positive", "neutral", "negative"]
ARTIFACTS = Path(os.getenv("ARTIFACT_DIR", "/artifacts"))
BASELINE = ARTIFACTS / "baseline.joblib"


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def texts_groups(texts):
    return [re.sub(r"\W+", " ", text.casefold()).strip() for text in texts]


def read_phrasebank(path):
    examples = []
    for line in path.read_text(encoding="iso-8859-1").splitlines():
        if line.strip():
            text, label = line.rsplit("@", 1)
            if label.strip() not in LABELS or not text.strip():
                raise ValueError("Expected the original Financial PhraseBank text@label format")
            examples.append((text.strip(), label.strip()))
    return tuple(map(np.array, zip(*examples, strict=True)))


def training(args):
    texts, labels = read_phrasebank(args.phrasebank)
    groups = texts_groups(texts)
    outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    train, test = next(outer.split(texts, labels, groups))
    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=20_000)),
        ("lr", LogisticRegression(max_iter=1000, random_state=42)),
    ])
    grid = GridSearchCV(
        pipeline, {"lr__C": [.3, 1, 3], "lr__class_weight": [None, "balanced"]},
        scoring="f1_macro", cv=StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42),
    )
    grid.fit(texts[train], labels[train], groups=np.array(groups)[train])
    output = {
        "training_source": str(args.phrasebank.name), "sha256": fingerprint(args.phrasebank),
        "parameters": grid.best_params_, "train_count": len(train), "test_count": len(test),
        "cross_validation_macro_f1": grid.best_score_,
        "baseline_test_macro_f1": f1_score(labels[test], grid.predict(texts[test]), average="macro"),
        "dummy_test_macro_f1": f1_score(labels[test], DummyClassifier(strategy="most_frequent")
                                        .fit(texts[train, None], labels[train]).predict(texts[test, None]), average="macro"),
    }
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    temporary = BASELINE.with_suffix(".tmp")
    joblib.dump(grid.best_estimator_, temporary)
    temporary.replace(BASELINE)
    (ARTIFACTS / "training.json").write_text(json.dumps(output, indent=2))
    (ARTIFACTS / "training-fingerprints.json").write_text(json.dumps(sorted({
        hashlib.sha256(group.encode()).hexdigest() for group in groups
    })))
    print(json.dumps(output, indent=2))


def read_benchmark(path):
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows or {row["label"] for row in rows} != set(LABELS):
        raise ValueError("Benchmark must include headline,label columns and all three classes")
    headlines = [row["headline"].strip() for row in rows]
    groups = texts_groups(headlines)
    if not all(headlines) or len(groups) != len(set(groups)):
        raise ValueError("Benchmark contains empty or duplicated headlines")
    return headlines, [row["label"] for row in rows]


def measure(args):
    texts, actual = read_benchmark(args.benchmark)
    start = time.perf_counter()
    if args.model == "finbert":
        from app.sentiment import MODEL_ID, REVISION, load_model, predict
        load_model()

        def probabilities(batch):
            return np.array([[row[label] for label in LABELS] for row in predict(batch)])

        from huggingface_hub import try_to_load_from_cache
        weights = try_to_load_from_cache(MODEL_ID, "model.safetensors", revision=REVISION)
        artifact = Path(weights)
        revision = REVISION
    else:
        model = joblib.load(BASELINE)

        def probabilities(batch):
            return model.predict_proba(batch)[:, [list(model.classes_).index(label) for label in LABELS]]

        artifact = BASELINE
        revision = fingerprint(BASELINE)
    probabilities(texts[:8])
    cold_ms = (time.perf_counter() - start) * 1000
    durations = []
    for _ in range(3):
        start = time.perf_counter()
        probs = np.concatenate([probabilities(texts[offset:offset + 8]) for offset in range(0, len(texts), 8)])
        durations.append((time.perf_counter() - start) * 1000 / len(texts))
    probs = probs / probs.sum(axis=1, keepdims=True)
    predicted = np.array(LABELS)[probs.argmax(axis=1)]
    ordered = sorted(LABELS)
    print(json.dumps({
        "id": args.model, "revision": revision, "accuracy": accuracy_score(actual, predicted),
        "macro_f1": f1_score(actual, predicted, average="macro"),
        "weighted_f1": f1_score(actual, predicted, average="weighted"),
        "log_loss": log_loss(actual, probs[:, [LABELS.index(label) for label in ordered]], labels=ordered),
        "per_class": classification_report(actual, predicted, labels=LABELS, output_dict=True, zero_division=0),
        "confusion": confusion_matrix(actual, predicted, labels=LABELS).tolist(),
        "cold_ms": cold_ms, "warm_ms_per_headline": float(np.median(durations)),
        "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        "artifact_mib": artifact.stat().st_size / (1024 * 1024),
        "errors": [{"headline": headline, "expected": target, "predicted": str(guess)}
                   for headline, target, guess in zip(texts, actual, predicted, strict=True) if target != guess],
    }))


def evaluate(args):
    headlines, _ = read_benchmark(args.benchmark)
    training_hashes = set(json.loads((ARTIFACTS / "training-fingerprints.json").read_text()))
    if any(hashlib.sha256(group.encode()).hexdigest() in training_hashes for group in texts_groups(headlines)):
        raise ValueError("Benchmark overlaps the baseline's Financial PhraseBank inputs")
    result = {
        "dataset": f"{args.benchmark.name} · {len(headlines)} independently authored headlines",
        "dataset_sha256": fingerprint(args.benchmark),
        "models": [
            json.loads(subprocess.check_output([sys.executable, "-m", "research.pipeline", "measure", model,
                                               "--benchmark", str(args.benchmark)], text=True))
            for model in ("logistic-regression", "finbert")
        ],
    }
    temporary = ARTIFACTS / "evaluation.tmp"
    temporary.write_text(json.dumps(result, indent=2))
    temporary.replace(ARTIFACTS / "evaluation.json")
    print(f"Saved {ARTIFACTS / 'evaluation.json'}")


def main():
    default_benchmark = Path(__file__).with_name("benchmark.csv")
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    train = sub.add_parser("train")
    train.add_argument("--phrasebank", type=Path, default=Path("/imports/Sentences_75Agree.txt"))
    evaluation = sub.add_parser("evaluate")
    evaluation.add_argument("--benchmark", type=Path, default=default_benchmark)
    measurement = sub.add_parser("measure")
    measurement.add_argument("model", choices=("finbert", "logistic-regression"))
    measurement.add_argument("--benchmark", type=Path, default=default_benchmark)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        {"train": training, "evaluate": evaluate, "measure": measure}[args.command](args)


if __name__ == "__main__":
    main()
