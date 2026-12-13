# FinPulse

FinPulse is a local research dashboard for financial news sentiment. Search companies, browse headline classifications, compare sentiment trends, and explore how news aligns with US market returns. FinBERT can score headlines on CPU. The independently authored benchmark compares it with a TF-IDF and Logistic Regression baseline.

![FinPulse dashboard with fictional headlines and sentiment charts](docs/screenshots/dashboard.png)

## Run with Podman

From the project root, with rootless Podman configured:

```bash
./infrastructure/finpulse doctor
./infrastructure/finpulse up
```

Open [FinPulse](http://127.0.0.1:8080). The default workspace seeds fictional companies and prices without a financial data key. Initial builds pull base images and dependencies. Subsequent synthetic runs use local images and volumes. The optional Makefile wraps common commands. Use the scripts directly when Make is unavailable.

```bash
./infrastructure/finpulse model-download
./infrastructure/finpulse test
./infrastructure/finpulse logs
./infrastructure/finpulse down
```

The model download enables the FinBERT playground. The synthetic dashboard uses fixture classifications so the rest of the demo works before the download. Stop and restart the pod after changing environment configuration. `down` preserves named volumes. Set `FINPULSE_PORT` before startup to select a different local port.

## Private data sources

Copy `.env.example` to `.env.live`, set `DATA_MODE=live`, and use `FINPULSE_ENV_FILE=.env.live` for each live command. Provide a personal `FINNHUB_API_KEY` and a positive `FINNHUB_RETENTION_HOURS` matching your permitted storage interval. Download FinBERT first. Search the US company catalog and click **Refresh news** for a company. Finnhub lists 60 calls per minute and one year of company news on the free plan. The adapter uses a 90-day request, 30-minute default cache, and a local pacing limit of one call per 1.25 seconds. [Pricing](https://www.finnhub.io/pricing) · [API documentation](https://www.finnhub.io/docs/api)

Keep Finnhub content and derived results private. The live API periodically deletes expired news and hides expired records immediately from dashboard results. If your data subscription ends, stop the live API container with `podman stop finpulse-live-api`. Leave its database running and run `FINPULSE_ENV_FILE=.env.live ./infrastructure/finpulse purge-finnhub`. Clean any separately saved copies under the same terms. [Finnhub terms](https://www.finnhub.io/terms-of-service)

Import adjusted prices from **Sentiment & returns** with a permitted CSV and source description. Use the header `symbol,date,adjusted_close` and one trading session per line. If authorized to automate access to Yahoo Finance, enable `ENABLE_YFINANCE=true` and use `POST /api/v1/companies/{symbol}/prices/refresh` with `X-FinPulse: local`. Yahoo's terms apply to the data. [Yahoo terms](https://legal.yahoo.com/in/en/yahoo/terms/otos/index.html) · [yfinance](https://github.com/ranaroussi/yfinance)

## Reproduce the local model comparison

1. Obtain the Financial PhraseBank archive from the dataset card. Extract `Sentences_75Agree.txt` into the ignored `data/imports/` directory. [Dataset and license](https://huggingface.co/datasets/takala/financial_phrasebank)
2. Run `./infrastructure/finpulse model-download`.
3. Run `./infrastructure/finpulse train` and then `./infrastructure/finpulse evaluate`.
4. Open **Model evaluation** to see measured metrics.

See the [evaluation protocol](docs/evaluation.md), [third-party notices](THIRD_PARTY_NOTICES.md), [system architecture](docs/architecture.md), and [architecture decisions](docs/adr/README.md).

## Testing and project layout

| Location | Purpose |
|---|---|
| `backend/app` | API, ingestion, modeling, analytics and data access |
| `backend/migrations` | Versioned PostgreSQL schema |
| `backend/tests` | Business logic and database tests |
| `frontend/src` | React pages, components and charts |
| `frontend/e2e` | Desktop and mobile Playwright workflows |
| `research` | Baseline training, held-out evaluation and authored benchmark |
| `infrastructure` | Rootless Podman build and lifecycle commands |
| `docs` | Diagrams, methodology and architecture decisions |

The container test command runs the Python suite. To include database integration tests, use a dedicated migrated synthetic instance and run `podman exec --env FINPULSE_TEST_DB=1 finpulse-synthetic-api pytest -q`. Run Playwright from the frontend with browser dependencies installed and the app reachable at `FINPULSE_TEST_URL` (default `http://127.0.0.1:8080`).

For a portfolio walkthrough, compare ACME and NOVA, examine coverage on the correlation page, then discuss FinBERT versus the baseline using the evaluation results. Capture screenshots in synthetic mode.
