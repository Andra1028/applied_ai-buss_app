import json
import os
import re
from collections import defaultdict
from datetime import datetime
import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error
from .core import DATA, connect, distance, parse_time, trip_stops

FEATURES = ['elapsed_s', 'distance_m', 'weekday', 'hour', 'speed_kmh', 'target_distance_m', 'stops_ahead']


def features(row, stop):
    return [row['elapsed_s'], row['distance_m'], row['weekday'], row['hour'], row['speed_kmh'] if row['speed_kmh'] is not None else 0,
            distance(row['lat'], row['lon'], stop['lat'], stop['lon']), max(0, stop['sequence'] - row['nearest_stop_sequence'])]


def samples(db, source, radius):
    journeys = defaultdict(list)
    for row in db.execute('SELECT * FROM observations WHERE source=? ORDER BY observed_at', (source,)):
        journeys[row['journey_id']].append(row)
    result = []
    for rows in journeys.values():
        stops = trip_stops(db, rows[0]['trip_id'])
        for stop in stops:
            # First observed point inside radius is an approximate arrival, not an exact timestamp.
            hits = [i for i, row in enumerate(rows) if distance(row['lat'], row['lon'], stop['lat'], stop['lon']) <= radius]
            if not hits: continue
            hit = hits[0]; arrival = parse_time(rows[hit]['observed_at'])
            for row in rows[:hit]:
                if row['nearest_stop_sequence'] > stop['sequence']: continue
                seconds = (arrival - parse_time(row['observed_at'])).total_seconds()
                if 0 < seconds <= 7200:
                    result.append((row['journey_id'], row['observed_at'], features(row, stop), seconds, stop['stop_id']))
    return result


def main():
    db = connect(); source = os.getenv('DATA_SOURCE', 'real')
    if source not in ('real', 'synthetic'): raise SystemExit('DATA_SOURCE trebuie să fie real sau synthetic')
    label = os.getenv('MODEL_LABEL', 'model_1.0')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', label): raise SystemExit('MODEL_LABEL invalid')
    radius = float(os.getenv('ARRIVAL_RADIUS_M', '50'))
    data = samples(db, source, radius)
    groups = sorted({(r[1], r[0]) for r in data})
    first = {}
    for timestamp, journey in groups: first.setdefault(journey, timestamp)
    ordered = sorted(first, key=first.get)
    if len(ordered) < 5 or len(data) < 50: raise SystemExit(f'Date insuficiente: {len(ordered)} curse și {len(data)} exemple; minimum 5 curse și 50 exemple.')
    split = max(1, int(len(ordered)*0.8)); train_ids = set(ordered[:split])
    train = [r for r in data if r[0] in train_ids]; test = [r for r in data if r[0] not in train_ids]
    X = np.array([r[2] for r in train]); y = np.array([r[3] for r in train]); xt = np.array([r[2] for r in test]); yt = np.array([r[3] for r in test])
    model = HistGradientBoostingRegressor(max_iter=150, random_state=42, min_samples_leaf=10).fit(X, y)
    alternative = samples(db, source, 100 if radius != 100 else 30)
    report = {'label': label, 'source': source, 'radius_m': radius, 'alternative_radius_m': 100 if radius != 100 else 30,
              'examples': len(data), 'alternative_examples': len(alternative), 'train_journeys': len(train_ids), 'test_journeys': len(ordered)-len(train_ids),
              'train_examples': len(train), 'test_examples': len(test), 'model_mae_seconds': round(mean_absolute_error(yt, model.predict(xt)), 1),
              'median_baseline_mae_seconds': round(mean_absolute_error(yt, np.full(len(yt), np.median(y))), 1),
              'trained_at': datetime.now().astimezone().isoformat(), 'features': FEATURES}
    directory = DATA / 'models'; directory.mkdir(exist_ok=True)
    target = directory / f'{label}.joblib'
    if target.exists(): raise SystemExit('Eticheta există deja; alegeți un MODEL_LABEL nou.')
    temp = directory / f'.{label}.tmp'
    joblib.dump({'model': model, 'report': report}, temp); temp.replace(target)
    (directory / f'{label}.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))

if __name__ == '__main__': main()
