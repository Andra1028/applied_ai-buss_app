# 24B Cluj - Data Collection and Arrival Estimation

Four Docker services use the same SQLite database in `data/`: `collector` tracks individual 24B vehicles, `synthetic` generates compatible observations, `trainer` trains a CPU model, and `web` displays estimates. The code is a research prototype. It has not yet been evaluated on real data.

## Team

This table maps repository handles to the students who worked on the project.

| Repository handle | Student name   | Email                          |
| ----------------- | -------------- | ------------------------------ |
| `@Andra1028`      | Andra Anghel   | andra.anghel@stud.ubbcluj.ro   |
| `@aabgx`          | Andreea Bugnar | andreea.bugnar@stud.ubbcluj.ro |
| `@Catalin-web`    | Catalin Bugnar | catalin.bugnar@stud.ubbcluj.ro |

Add one row for each student who contributed through another account. A student ID is not needed unless the course requires it.

## Getting started

1. Install Docker Desktop and start the Linux engine. Copy the configuration with `Copy-Item .env.example .env` in PowerShell or `cp .env.example .env` on Linux.
2. In `.env`, set `TRANZY_API_KEY` and `TRANZY_AGENCY_ID` for CTP Cluj. You must obtain the key from Tranzy. Check the agency identifier in the API response. Do not commit `.env`.
3. Run `docker compose up --build -d collector web` and follow the collector logs with `docker compose logs -f collector`. Open http://127.0.0.1:8080. The official GTFS archive is downloaded on the first run. Only 24B trips and stops are imported. To use a local file, place it in `data/` and set `GTFS_PATH=/data/CLUJ.zip`.
4. After collecting at least five journeys and 50 examples with observed arrivals, run `docker compose run --rm -e MODEL_LABEL=model_1.0 trainer`. The model and its JSON report are saved in `data/models/`. Set the same `MODEL_LABEL` in `.env`, then run `docker compose up -d --force-recreate web`.

For weekly retraining, run the same command with a new label, for example:

```powershell
docker compose run --rm -e MODEL_LABEL=model_1.1 trainer
```

Retraining is not scheduled automatically. You can run it from Task Scheduler or cron. Training uses all real data collected up to that point. Existing labels are never overwritten.

Review the report, update `MODEL_LABEL` in `.env`, and recreate the web service as shown above. Data remains available after the containers stop. Do not delete the `data/` directory.

## Model evaluation

Training reports contain a chronological holdout MAE and a median baseline. A separate evaluator provides a stronger out-of-time check for any saved model:

```powershell
.\evaluate-model.ps1 -Label model_cool_2
```

The default `Auto` mode uses labelled journeys that started after the model's training time. If none are available yet, it falls back to the latest 20% of chronological journeys that were excluded from model fitting during training. The evaluator does not retrain the model.

You can select the behavior explicitly:

```powershell
.\evaluate-model.ps1 -Label model_cool_2 -Mode PostTraining
.\evaluate-model.ps1 -Label model_cooler -Mode Holdout
```

`PostTraining` is the strongest check because it uses data collected later. `Holdout` is useful immediately after training a model, before new complete arrival labels have accumulated. The evaluator reports:

- mean absolute error (MAE)
- root mean squared error (RMSE)
- median and 90th-percentile absolute error
- prediction bias
- R-squared
- the percentage of predictions within 30, 60, and 120 seconds
- improvement over a constant median baseline built from pre-training examples

The full report is written to `data/evaluations/<label>_evaluation.json`. Row-level targets, predictions, and errors are written to `data/evaluations/<label>_predictions.csv`. Per-journey metrics in the JSON file help reveal journeys where the model performs poorly.

After starting the application, open http://127.0.0.1:8081/evaluation to explore the generated reports. The evaluation dashboard shows model and baseline errors, threshold accuracy, bias, R-squared, coverage, and journey-level results. If several evaluated models exist, select one from the report list.

The saved `model_cool_2` report demonstrates a large MAE improvement over its median baseline on post-training journeys. Read the current values from the report or dashboard. They can change when the evaluator is run again after collecting more labelled observations.

These metrics measure performance against arrival labels derived from the 50-metre GPS rule. They do not prove exact physical arrival times and do not compare the model with the official timetable.

## Synthetic data

`docker compose run --rm synthetic` generates synthetic journeys using the real stops imported from GTFS.

Use the following command to train from synthetic data:

```powershell
docker compose run --rm -e DATA_SOURCE=synthetic -e MODEL_LABEL=synthetic_1 trainer
```

`DATA_SOURCE` keeps real and synthetic data separate. A model trained on synthetic data must not be considered valid for public use. The interface marks synthetic models and still requires recent real vehicle positions.

Optional variables:

- `SYNTHETIC_JOURNEYS`
- `SYNTHETIC_DAYS`
- `SYNTHETIC_SEED`

## Data format and method

The `observations` table uses the same schema for both data sources:

- `source`
- `vehicle_id`
- `journey_id`
- `trip_id`
- `observed_at` in UTC
- latitude and longitude
- `elapsed_s`
- `distance_m`
- speed
- nearest stop and its sequence
- distance to the nearest stop
- weekday, where Monday is `0`
- local hour
- optional `temperature_c`
- optional `precipitation_mm`

Weather is not imported yet, so the weather fields are `NULL`.

Distance is the sum of straight-line GPS segments. Time and distance start at the first observed position, which may not be the route's first stop. A gap longer than 30 minutes, a trip change, or an implausible GPS jump starts a new journey segment.

Identical consecutive positions are ignored for each vehicle. Because of this, a vehicle that remains stationary for a long time may have a displayed position that eventually becomes stale.

The default labelling rule considers the first recorded position within 50 metres of a stop to be an arrival. The label is the difference between that arrival time and an earlier observation from the same journey.

The report also includes the number of examples found with a 100-metre radius. If the main radius is 100 metres, it uses 30 metres as the alternative. This is a preliminary sensitivity check. The implementation does not interpolate missed arrivals between two polling calls.

The gradient-boosted model predicts the remaining seconds using distance to the stop, route progress, and time features. The report compares its MAE with a constant median baseline. The test set contains later journeys and is separated by journey.

This is not a comparison with the official timetable and is not a Chronos-2 evaluation.

The collector accepts only `trip_id` values associated with 24B. GTFS and Tranzy identifiers are not guaranteed to match. If they do not match, the collector may report zero saved observations. Any mapping must be verified with real responses instead of being assumed.

Also verify the actual Tranzy response structure, timezone-aware timestamps, and speed units using your own API credentials.

The interface uses only the latest real position for each vehicle when it is newer than `MAX_POSITION_AGE_SECONDS`. It only estimates arrivals for stops considered to be ahead of the vehicle. The nearest-stop method can make mistakes at intersections or on overlapping route sections.

Synthetic GPS data uses straight-line interpolation between stops and does not simulate real traffic. Synthetic scores do not measure operational performance.

Weather and city events are not integrated yet. They can be added later, using only information that would have been available at prediction time.

Sources: [CTP open data](https://ctpcj.ro/index.php/ro/despre-noi/open-data), [Tranzy API](https://api.tranzy.ai/v1/opendata), [Cluj GTFS](https://external.gtfs.ro/cluj/CLUJ.zip), and the [Tranzy Stats example](https://github.com/horace42/tranzy-stats).

## PowerShell scripts

Run these commands from the project directory after configuring `.env` and starting Docker Desktop:

```powershell
.\start-collector.ps1                 # Start the collector in the background
.\start-collector.ps1 -FollowLogs     # Start the collector and follow its logs
.\stop-collector.ps1                  # Stop the collector explicitly
.\generate-synthetic.ps1              # Generate 200 synthetic journeys
.\generate-synthetic.ps1 -Journeys 100 -Days 14 -Seed 42
.\train-model.ps1 -Source synthetic -Label synthetic_1
.\train-model.ps1 -Source real -Label model_1.0 -ArrivalRadius 50
.\evaluate-model.ps1 -Label model_1.0 # Evaluate on journeys collected after training
.\run-app.ps1 -ModelLabel model_1.0    # Start the collector and UI with the selected model
```

The scripts automatically use the project directory and rebuild the image when needed. `-ArrivalRadius` is measured in metres.

Use a new label for every training run. After reviewing the report, set the label in `.env` and run:

```powershell
docker compose up -d --force-recreate web
```

Synthetic data is generated from GTFS stops and remains separate from real data.

The collector started with `start-collector.ps1` runs in the background and continues after the terminal closes. Docker's `restart: unless-stopped` policy restarts it if the process or Docker restarts.

It continues running until you execute `stop-collector.ps1` or:

```powershell
docker compose stop collector
```

## Real-data dashboard

`run-app.ps1` also starts the `analytics` service at http://127.0.0.1:8081.

The dashboard reads only observations with `source=real` from SQLite and refreshes automatically every 30 seconds. It shows:

- observation, vehicle, and journey counts
- speed statistics
- hourly and weekday distributions
- direction coverage
- the most frequently observed vehicles and stops
- the latest accepted positions

The aggregated API is available at `GET /api/analytics`.

## Collector CSV export

The collector writes `data/real_observations.csv` at startup and after every successful polling cycle.

The file is a complete snapshot of all real observations, including data collected during earlier runs. It is replaced atomically instead of receiving direct row appends, so readers do not see a partially written file and duplicate rows are not added.

The CSV contains a header, uses UTF-8 encoding, and uses commas as separators.

SQLite remains the source of truth for deduplication, training, and the web interfaces. Manual changes to the CSV are not imported into the database.

If polling or writing fails, the CSV may fall behind the database. Check the collector logs.

After changing collector code, rebuild it with:

```powershell
docker compose up --build -d collector
```
