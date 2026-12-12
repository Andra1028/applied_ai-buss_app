# Project decisions

This file lists the main decisions made while building the project.

## 1. Focus only on bus 24B

**Choice:** The first version supports only line 24B.

**Why:** One line is enough to build and test the full flow. It also makes the data easier to check.

**Rejected:** Supporting all CTP lines from the start.

## 2. Collect our own history

**Choice:** Poll the Tranzy API and save vehicle positions over time.

**Why:** Tranzy provides live positions, but no historical data for training.

**Rejected:** Using the timetable as real travel-time data. A schedule is not an observed arrival.

## 3. Track each vehicle separately

**Choice:** Use `vehicle_id` to keep a separate series for each bus.

**Why:** Several 24B vehicles may run at the same time. Mixing their positions would produce wrong times and distances.

**Rejected:** Treating all 24B positions as one series.

## 4. Use Tranzy topology for live matching

**Choice:** Load 24B routes, trips, stops, and stop order from Tranzy when the collector starts.

**Why:** Live Tranzy trip IDs did not always match the IDs from the downloaded GTFS file. This caused the collector to save zero rows.

**Rejected:** Assuming that Tranzy and GTFS IDs are always the same. We also rejected hard-coded trip IDs.

## 5. Use SQLite as the main database

**Choice:** Store observations in SQLite and export real data to CSV.

**Why:** SQLite supports indexes, transactions, and duplicate checks. The CSV is useful for inspection and external analysis.

**Rejected:** Using CSV as the database. Direct CSV writes are harder to query and easier to corrupt.

The CSV is a snapshot. Editing it does not change the database.

## 6. Keep real and synthetic data in the same format

**Choice:** Use one observation schema and separate rows with the `source` field.

**Why:** The same training pipeline can work with either source. Synthetic data helps test the project while real data is being collected.

**Rejected:** A separate format and separate training code for synthetic data.

Synthetic scores are not treated as real-world results.

## 7. Ignore repeated positions

**Choice:** Do not save a new row when the same vehicle has the same coordinates in two consecutive calls.

**Why:** Repeated stationary data adds little value and can bias the dataset.

**Rejected:** Saving every API response.

## 8. Split vehicle data into journeys

**Choice:** Start a new journey after a trip change, a gap longer than 30 minutes, or an impossible GPS jump.

**Why:** A vehicle can serve several trips. Its elapsed time and distance must restart for each journey.

**Rejected:** Keeping one continuous series for the whole lifetime of a vehicle.

## 9. Derive time, distance, and stop features

**Choice:** Store elapsed time, travelled distance, weekday, local hour, nearest stop, stop sequence, and distance to the stop.

**Why:** Tranzy gives raw positions. The model needs features that describe route progress.

Distance is calculated between consecutive GPS points with the Haversine formula. It is an estimate, not an odometer value.

**Rejected:** Adding a map-matching or routing service to the first version.

## 10. Define arrival with a radius

**Choice:** A bus arrives when its first recorded position is within 50 metres of a stop.

**Why:** GPS data has positions, but no arrival events. The radius rule is simple and easy to explain.

We also count examples with a second radius, usually 100 metres. This shows how much the rule changes the dataset.

**Rejected:** Exact coordinate matching and speed-zero rules. GPS is not exact, and a stopped bus may be waiting in traffic.

## 11. Use a gradient-boosted model

**Choice:** Use scikit-learn's `HistGradientBoostingRegressor`.

**Why:** The data is tabular. The model trains quickly on a CPU and can learn nonlinear patterns.

**Rejected:** LLMs and GPU models. They are not needed here. Chronos-2 was deferred until we collect more real journeys.

## 12. Test on later journeys

**Choice:** Train on the first 80% of journeys and test on the latest 20%.

**Why:** This is closer to predicting future trips. It also prevents rows from the same journey appearing in both sets.

**Rejected:** A random row split, because it can leak very similar observations into the test set.

The report compares model MAE with a simple median baseline. It does not yet compare the model with the official timetable.

## 13. Version every model

**Choice:** Save models with labels such as `model_1.0`. Save a JSON report next to each model. Do not overwrite an existing label.

**Why:** We need to know which data and metrics belong to the deployed model. Labels also make rollback possible.

**Rejected:** Always overwriting a file called `model.joblib` or automatically using the newest model.

## 14. Use only recent real positions in the application

**Choice:** Predict from the latest real position of each vehicle. Ignore stale vehicles and stops already passed.

**Why:** A commuter needs an estimate based on a bus that is currently approaching the selected stop.

**Rejected:** Using synthetic or old positions in the live application.

The API returns both the earliest predicted bus and the nearest approaching bus. Distance is straight-line GPS distance.

## 15. Keep weather fields optional

**Choice:** Keep columns for temperature and precipitation, but leave them empty for now.

**Why:** Weather and city events may help later. The basic GPS pipeline had to work first.

**Rejected:** Adding fake weather values or using current weather for old observations.

## 16. Use separate Docker services

**Choice:** Run the collector, synthetic generator, trainer, main website, and analytics website as separate Compose services.

**Why:** They have different jobs and lifetimes. The collector runs continuously. Training and synthetic generation are one-time commands.

**Rejected:** Running everything in one process.

All services share the `data` directory.

## 17. Keep the collector running until it is stopped

**Choice:** Run it in the background with `restart: unless-stopped`.

**Why:** The dataset grows only while the collector is running.

**Rejected:** Requiring an open terminal or collecting only one batch.

PowerShell scripts are used for starting, stopping, training, generating data, and selecting a model.

## 18. Use Gunicorn for the web services

**Choice:** Run Flask through Gunicorn with multiple workers and threads.

**Why:** Flask's development server became unreliable after repeated calls.

The model is cached in memory. Database connections are read-only and closed after every request.

**Rejected:** Loading the model from disk on every prediction and leaving database connections open.

## 19. Use explicit IPv4 addresses

**Choice:** Publish the websites on `127.0.0.1:8080` and `127.0.0.1:8081`.

**Why:** Docker Desktop sometimes blocked requests made through `localhost` or IPv6 even when the containers were healthy.

**Rejected:** Publishing the prototype on all network interfaces.

## 20. Add a separate analytics page

**Choice:** Use a second website for real-data statistics.

**Why:** We need to check data volume, freshness, vehicles, journeys, directions, stops, and speed before trusting a model.

**Rejected:** Mixing data analysis into the commuter page or including synthetic rows in real statistics.

## 21. Evaluate saved models on later journeys

**Choice:** Evaluate a model only on labelled examples from journeys that started after its training time.

**Why:** This tests the saved artifact on observations it could not have seen during training. We report several error metrics and compare them with a median baseline.

**Rejected:** Using training rows as proof of accuracy or relying on one metric without row-level predictions.

## Work left for later

- Compare predictions with the official timetable.
- Test another arrival rule, such as radius plus dwell time.
- Evaluate Chronos-2 after collecting more real data.
- Add weather and city-event data.
- Use route-shape map matching if nearest-stop errors become important.
- Automate weekly training after defining rules for accepting a new model.
