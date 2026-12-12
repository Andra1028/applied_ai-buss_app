import os
import re
from datetime import datetime, timezone
from functools import lru_cache
import joblib
from flask import Flask, jsonify, request, send_from_directory
from .core import DATA, connect_readonly, distance, parse_time, trip_stops
from .train import features

app = Flask(__name__, static_folder='../static')


@lru_cache(maxsize=8)
def load_model(label):
    path = DATA / 'models' / f'{label}.joblib'
    if not path.exists():
        raise FileNotFoundError(path)
    return joblib.load(path)

@app.get('/')
def index(): return send_from_directory(app.static_folder, 'index.html')

@app.get('/api/stops')
def stops():
    db = connect_readonly()
    try:
        return jsonify([dict(r) for r in db.execute('SELECT stop_id, name FROM stops ORDER BY name')])
    finally:
        db.close()

@app.get('/api/predict')
def predict():
    stop_id = request.args.get('stop_id', '')
    label = os.getenv('MODEL_LABEL', 'model_1.0')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', label): return jsonify(error='Invalid model label.'), 503
    try:
        bundle = load_model(label)
    except FileNotFoundError:
        return jsonify(error='The model is unavailable. Train a model first.'), 503
    db = connect_readonly()
    try:
        if not db.execute('SELECT 1 FROM stops WHERE stop_id=?', (stop_id,)).fetchone():
            return jsonify(error='Unknown stop.'), 400
        rows = db.execute('''SELECT o.* FROM observations o JOIN
            (SELECT vehicle_id, MAX(observed_at) AS latest FROM observations WHERE source='real' GROUP BY vehicle_id) latest
            ON latest.vehicle_id=o.vehicle_id AND latest.latest=o.observed_at WHERE o.source='real' ''').fetchall()
        now = datetime.now(timezone.utc); candidates = []
        for row in rows:
            age = (now - parse_time(row['observed_at'])).total_seconds()
            if age < 0 or age > int(os.getenv('MAX_POSITION_AGE_SECONDS', '180')): continue
            for stop in trip_stops(db, row['trip_id']):
                if stop['stop_id'] != stop_id or stop['sequence'] < row['nearest_stop_sequence']: continue
                prediction = max(0, float(bundle['model'].predict([features(row, stop)])[0]) - age)
                candidates.append({
                    'vehicle_id': row['vehicle_id'],
                    'seconds': round(prediction),
                    'age_seconds': round(age),
                    'direction': db.execute('SELECT direction_id FROM trips WHERE trip_id=?', (row['trip_id'],)).fetchone()[0],
                    'distance_to_stop_m': round(distance(row['lat'], row['lon'], stop['lat'], stop['lon'])),
                })
    finally:
        db.close()
    if not candidates: return jsonify(error='No 24B vehicle with a recent position is available for this stop.'), 404
    return jsonify(
        best=min(candidates, key=lambda x: x['seconds']),
        nearest=min(candidates, key=lambda x: x['distance_to_stop_m']),
        model=label,
        training_source=bundle['report']['source'],
        candidates=len(candidates),
    )

if __name__ == '__main__': app.run(host='0.0.0.0', port=8080)
