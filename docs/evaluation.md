# Evaluation protocol

Use Financial PhraseBank v1.0, 75% agreement, for baseline training. Fit TF-IDF on inner training folds in a scikit-learn pipeline. Group normalized duplicates before splitting. Select settings by macro F1. Report the baseline's held-out PhraseBank result and a majority-class sanity check separately.

The bundled independent benchmark contains 60 fictional, pre-labeled English headlines with 20 examples per class. Treat it as a smoke benchmark. The planned 300-example benchmark would increase coverage. Label from the named issuer's perspective. Expected financial benefit is positive, expected deterioration is negative, and administrative items with no directional implication are neutral. Write and freeze examples before evaluation. Treat repeated issuers and scenarios as correlated when interpreting scores. Keep ambiguous cases separate pending agreement from a second reviewer.

The evaluation reports accuracy, macro and weighted F1, per-class metrics, confusion matrices, log loss, model weight/artifact size, cold load plus first batch, median warm per-headline latency over three passes of batches of eight, and process peak RSS. Each model gets a fresh process. A model's peak RSS includes interpreter and imported libraries. The report also retains all misclassified examples for error analysis.

Source and attribution for baseline training. [Pekka Malo et al., Financial PhraseBank](https://huggingface.co/datasets/takala/financial_phrasebank)

FinBERT model and weight license. [ProsusAI/finbert](https://huggingface.co/ProsusAI/finbert)

## Verified local run

Results below are from the bundled 60-headline benchmark on CPU, with the pinned FinBERT weights and the Financial PhraseBank 75%-agreement baseline.

| Model | Accuracy | Macro F1 | Median warm inference per headline |
|---|---:|---:|---:|
| TF-IDF + Logistic Regression | 0.467 | 0.365 | 0.054 ms |
| FinBERT | 0.917 | 0.913 | 18.531 ms |

The baseline achieved 0.804 macro F1 on its own 691-example PhraseBank holdout. The majority-class baseline achieved 0.256 there. The difference between the two baseline scores illustrates sensitivity to dataset choice. The independent benchmark has a balanced, authored distribution, with a single author and repeated issuer names. These results describe the test set and this computer.
