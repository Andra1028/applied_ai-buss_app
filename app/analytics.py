import json
import re
from datetime import datetime, timezone

from flask import Flask, jsonify, send_from_directory

from .core import DATA, connect_readonly, parse_time


app = Flask(__name__, static_folder='../static')


@app.get('/')
def index():
    return send_from_directory(app.static_folder, 'analytics.html')


@app.get('/evaluation')
def evaluation_page():
    return send_from_directory(app.static_folder, 'evaluation.html')


@app.get('/api/evaluations')
def evaluations():
    reports = []
    directory = DATA / 'evaluations'
    if directory.exists():
        for path in directory.glob('*_evaluation.json'):
            try:
                payload = json.loads(path.read_text(encoding='utf-8'))
                reports.append({
                    'model_label': payload['model_label'],
                    'training_source': payload.get('training_source'),
                    'model_trained_at': payload.get('model_trained_at'),
                    'evaluation_end': payload.get('evaluation_end'),
                    'evaluation_examples': payload.get('evaluation_examples'),
                    'evaluation_journeys': payload.get('evaluation_journeys'),
                    'evaluation_type': payload.get('evaluation_type'),
                    'mae_seconds': payload.get('model_metrics', {}).get('mae_seconds'),
                })
            except (OSError, ValueError, KeyError, TypeError):
                continue
    reports.sort(key=lambda report: report.get('evaluation_end') or '', reverse=True)
    return jsonify(reports=reports)


@app.get('/api/evaluations/<label>')
def evaluation(label):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', label):
        return jsonify(error='Invalid model label.'), 400
    path = DATA / 'evaluations' / f'{label}_evaluation.json'
    if not path.exists():
        return jsonify(error='Evaluation report not found.'), 404
    try:
        return jsonify(json.loads(path.read_text(encoding='utf-8')))
    except (OSError, ValueError):
        return jsonify(error='Evaluation report is invalid.'), 500


@app.get('/api/analytics')
def analytics():
    db = connect_readonly()
    summary = dict(db.execute('''
        SELECT COUNT(*) AS observations,
               COUNT(DISTINCT vehicle_id) AS vehicles,
               COUNT(DISTINCT journey_id) AS journeys,
               MIN(observed_at) AS first_observation,
               MAX(observed_at) AS last_observation,
               ROUND(AVG(speed_kmh), 1) AS average_speed_kmh,
               ROUND(MAX(speed_kmh), 1) AS maximum_speed_kmh,
               SUM(CASE WHEN speed_kmh IS NULL THEN 1 ELSE 0 END) AS missing_speed,
               SUM(CASE WHEN temperature_c IS NOT NULL THEN 1 ELSE 0 END) AS weather_observations
        FROM observations WHERE source='real'
    ''').fetchone())

    summary['generated_at'] = datetime.now(timezone.utc).isoformat()
    if summary['last_observation']:
        summary['last_observation_age_seconds'] = max(
            0, round((datetime.now(timezone.utc) - parse_time(summary['last_observation'])).total_seconds())
        )
    else:
        summary['last_observation_age_seconds'] = None

    daily = [dict(row) for row in db.execute('''
        SELECT SUBSTR(observed_at, 1, 10) AS day,
               COUNT(*) AS observations,
               COUNT(DISTINCT vehicle_id) AS vehicles,
               COUNT(DISTINCT journey_id) AS journeys
        FROM observations WHERE source='real'
        GROUP BY day ORDER BY day
    ''')]
    hourly = [dict(row) for row in db.execute('''
        SELECT hour, COUNT(*) AS observations,
               COUNT(DISTINCT vehicle_id) AS vehicles,
               ROUND(AVG(speed_kmh), 1) AS average_speed_kmh
        FROM observations WHERE source='real'
        GROUP BY hour ORDER BY hour
    ''')]
    weekdays = [dict(row) for row in db.execute('''
        SELECT weekday, COUNT(*) AS observations,
               COUNT(DISTINCT journey_id) AS journeys,
               ROUND(AVG(speed_kmh), 1) AS average_speed_kmh
        FROM observations WHERE source='real'
        GROUP BY weekday ORDER BY weekday
    ''')]
    directions = [dict(row) for row in db.execute('''
        SELECT o.trip_id, COALESCE(t.direction_id, '') AS direction_id,
               COUNT(*) AS observations,
               COUNT(DISTINCT o.vehicle_id) AS vehicles,
               COUNT(DISTINCT o.journey_id) AS journeys,
               ROUND(AVG(o.speed_kmh), 1) AS average_speed_kmh
        FROM observations o LEFT JOIN trips t USING(trip_id)
        WHERE o.source='real'
        GROUP BY o.trip_id, t.direction_id ORDER BY o.trip_id
    ''')]
    vehicles = [dict(row) for row in db.execute('''
        WITH journey_distance AS (
            SELECT vehicle_id, journey_id, MAX(distance_m) AS distance_m
            FROM observations WHERE source='real'
            GROUP BY vehicle_id, journey_id
        ), totals AS (
            SELECT vehicle_id, ROUND(SUM(distance_m) / 1000.0, 2) AS distance_km
            FROM journey_distance GROUP BY vehicle_id
        )
        SELECT o.vehicle_id, COUNT(*) AS observations,
               COUNT(DISTINCT o.journey_id) AS journeys,
               ROUND(AVG(o.speed_kmh), 1) AS average_speed_kmh,
               totals.distance_km, MAX(o.observed_at) AS last_seen
        FROM observations o JOIN totals USING(vehicle_id)
        WHERE o.source='real'
        GROUP BY o.vehicle_id ORDER BY observations DESC, o.vehicle_id LIMIT 20
    ''')]
    stops = [dict(row) for row in db.execute('''
        SELECT o.nearest_stop_id AS stop_id,
               COALESCE(s.name, o.nearest_stop_id) AS name,
               COUNT(*) AS observations,
               COUNT(DISTINCT o.vehicle_id) AS vehicles,
               ROUND(AVG(o.nearest_stop_distance_m), 1) AS average_distance_m
        FROM observations o LEFT JOIN stops s ON s.stop_id=o.nearest_stop_id
        WHERE o.source='real' AND o.nearest_stop_id IS NOT NULL
        GROUP BY o.nearest_stop_id, s.name
        ORDER BY observations DESC, name LIMIT 15
    ''')]
    recent = [dict(row) for row in db.execute('''
        SELECT o.observed_at, o.vehicle_id, o.trip_id,
               COALESCE(s.name, o.nearest_stop_id) AS nearest_stop,
               ROUND(o.nearest_stop_distance_m, 0) AS stop_distance_m,
               ROUND(o.speed_kmh, 1) AS speed_kmh
        FROM observations o LEFT JOIN stops s ON s.stop_id=o.nearest_stop_id
        WHERE o.source='real' ORDER BY o.observed_at DESC LIMIT 12
    ''')]
    db.close()
    return jsonify(
        summary=summary, daily=daily, hourly=hourly, weekdays=weekdays,
        directions=directions, vehicles=vehicles, stops=stops, recent=recent,
    )


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8081)
