# ADR 0003 · Local inference and evaluation

**Accepted · 2026-12-13**

Use pinned FinBERT weights and a local CPU runtime. Begin with short headline batches and minimal cleaning. Store the model revision on predictions. Compare FinBERT with TF-IDF and Logistic Regression using a frozen, independently authored benchmark. Use Financial PhraseBank for baseline training and baseline-only validation because FinBERT already trained on PhraseBank.

Synthetic dashboard scores are generated fixtures. The headline playground executes real FinBERT with downloaded weights. Benchmark outputs and trusted model artifacts remain local. Release measured scores with clear attribution and describe sample size, class balance and the limits of authored examples.
