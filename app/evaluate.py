import csv
import json
import math
import os
import re
import tempfile
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import joblib
import numpy as np
from sklearn.metrics import mean_absolute_error, median_absolute_error, r2_score

from .core import DATA, connect_readonly, parse_time
from .train import samples


def metrics(actual, predicted):
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    if not len(actual):
        raise ValueError('No evaluation examples')
    errors = predicted - actual
    absolute = np.abs(errors)
    return {
        'mae_seconds': round(float(mean_absolute_error(actual, predicted)), 1),
        'rmse_seconds': round(float(np.sqrt(np.mean(errors ** 2))), 1),
        'median_absolute_error_seconds': round(float(median_absolute_error(actual, predicted)), 1),
        'p90_absolute_error_seconds': round(float(np.percentile(absolute, 90)), 1),
        'bias_seconds': round(float(np.mean(errors)), 1),
        'r2': round(float(r2_score(actual, predicted)), 3) if len(actual) > 1 else None,
        'within_30_seconds_pct': round(float(np.mean(absolute <= 30) * 100), 1),
        'within_60_seconds_pct': round(float(np.mean(absolute <= 60) * 100), 1),
        'within_120_seconds_pct': round(float(np.mean(absolute <= 120) * 100), 1),
    }


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w', encoding='utf-8', dir=path.parent,
            prefix=f'.{path.stem}-', suffix='.tmp', delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(payload, stream, indent=2)
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def atomic_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    fields = [
        'journey_id', 'observed_at', 'target_stop_id', 'actual_seconds', 'predicted_seconds',
        'error_seconds', 'absolute_error_seconds',
    ]
    try:
        with tempfile.NamedTemporaryFile(
            mode='w', encoding='utf-8', newline='', dir=path.parent,
            prefix=f'.{path.stem}-', suffix='.tmp', delete=False,
        ) as stream:
            temporary = Path(stream.name)
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def main():
    label = os.getenv('MODEL_LABEL', 'model_1.0')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', label):
        raise SystemExit('Invalid MODEL_LABEL')
    model_path = DATA / 'models' / f'{label}.joblib'
    if not model_path.exists():
        raise SystemExit(f'Model not found: {model_path}')

    bundle = joblib.load(model_path)
    report = bundle['report']
    source = report['source']
    radius = float(report['radius_m'])
    trained_at = parse_time(report['trained_at'])
    mode = os.getenv('EVALUATION_MODE', 'auto').lower()
    if mode not in ('auto', 'post_training', 'holdout'):
        raise SystemExit('EVALUATION_MODE must be auto, post_training, or holdout')

    db = connect_readonly()
    try:
        data = samples(db, source, radius)
    finally:
        db.close()
    if not data:
        raise SystemExit('No labelled examples are available')

    journey_start = {}
    for journey_id, observed_at, *_ in data:
        timestamp = parse_time(observed_at)
        journey_start[journey_id] = min(timestamp, journey_start.get(journey_id, timestamp))

    # A sample only existed at training time if both its observation and derived
    # arrival happened before the model's recorded training timestamp.
    pre_training = [
        row for row in data
        if parse_time(row[1]) + timedelta(seconds=float(row[3])) <= trained_at
    ]
    pre_training_starts = {}
    for row in pre_training:
        timestamp = parse_time(row[1])
        pre_training_starts[row[0]] = min(timestamp, pre_training_starts.get(row[0], timestamp))
    ordered = sorted(pre_training_starts, key=pre_training_starts.get)
    if len(ordered) < 2:
        raise SystemExit('Not enough pre-training labelled journeys for evaluation')
    split = max(1, int(len(ordered) * 0.8))
    training_ids = set(ordered[:split])
    holdout_ids = set(ordered[split:])
    reference = [row for row in pre_training if row[0] in training_ids]
    holdout = [row for row in pre_training if row[0] in holdout_ids]
    post_training = [row for row in data if journey_start[row[0]] > trained_at]

    if mode == 'post_training':
        if not post_training:
            raise SystemExit('No post-training labelled journeys are available yet. Use -Mode Holdout or wait for new journeys.')
        evaluation = post_training
        evaluation_type = 'out_of_time_post_training_journeys'
    elif mode == 'holdout':
        evaluation = holdout
        evaluation_type = 'training_time_chronological_holdout'
    elif post_training:
        evaluation = post_training
        evaluation_type = 'out_of_time_post_training_journeys'
    else:
        evaluation = holdout
        evaluation_type = 'training_time_chronological_holdout'

    if not reference or not evaluation:
        raise SystemExit('Not enough labelled examples for the selected evaluation mode')

    features = np.asarray([row[2] for row in evaluation], dtype=float)
    actual = np.asarray([row[3] for row in evaluation], dtype=float)
    predicted = np.maximum(0, bundle['model'].predict(features))
    baseline_value = float(np.median([row[3] for row in reference]))
    baseline = np.full(len(actual), baseline_value)

    model_metrics = metrics(actual, predicted)
    baseline_metrics = metrics(actual, baseline)
    improvement = (
        (baseline_metrics['mae_seconds'] - model_metrics['mae_seconds'])
        / baseline_metrics['mae_seconds'] * 100
        if baseline_metrics['mae_seconds'] else 0
    )

    per_journey = []
    grouped = defaultdict(list)
    prediction_rows = []
    for row, prediction in zip(evaluation, predicted):
        journey_id, observed_at, _, target, target_stop_id = row
        grouped[journey_id].append((target, prediction))
        error = float(prediction - target)
        prediction_rows.append({
            'journey_id': journey_id,
            'observed_at': observed_at,
            'target_stop_id': target_stop_id,
            'actual_seconds': round(float(target), 1),
            'predicted_seconds': round(float(prediction), 1),
            'error_seconds': round(error, 1),
            'absolute_error_seconds': round(abs(error), 1),
        })
    for journey_id, values in sorted(grouped.items(), key=lambda item: journey_start[item[0]]):
        journey_actual = [value[0] for value in values]
        journey_prediction = [value[1] for value in values]
        result = metrics(journey_actual, journey_prediction)
        per_journey.append({
            'journey_id': journey_id,
            'started_at': journey_start[journey_id].isoformat(),
            'examples': len(values),
            'mae_seconds': result['mae_seconds'],
            'rmse_seconds': result['rmse_seconds'],
            'bias_seconds': result['bias_seconds'],
        })

    payload = {
        'model_label': label,
        'training_source': source,
        'arrival_radius_m': radius,
        'model_trained_at': trained_at.isoformat(),
        'evaluation_type': evaluation_type,
        'evaluation_examples': len(evaluation),
        'evaluation_journeys': len(grouped),
        'evaluation_start': min(parse_time(row[1]) for row in evaluation).isoformat(),
        'evaluation_end': max(parse_time(row[1]) for row in evaluation).isoformat(),
        'model_metrics': model_metrics,
        'baseline': {
            'type': 'median_of_pre_training_labelled_examples',
            'constant_prediction_seconds': round(baseline_value, 1),
            **baseline_metrics,
        },
        'mae_improvement_over_baseline_pct': round(float(improvement), 1),
        'per_journey': per_journey,
        'interpretation': {
            'bias': 'Positive means the model predicts too late; negative means it predicts too early.',
            'scope': (
                'Only labelled examples from journeys that started after model training are evaluated.'
                if evaluation_type == 'out_of_time_post_training_journeys'
                else 'The latest 20% of pre-training journeys are used as the chronological holdout.'
            ),
        },
    }

    directory = DATA / 'evaluations'
    json_path = directory / f'{label}_evaluation.json'
    csv_path = directory / f'{label}_predictions.csv'
    atomic_json(json_path, payload)
    atomic_csv(csv_path, prediction_rows)
    print(json.dumps({
        'model_label': label,
        'evaluation_examples': len(evaluation),
        'evaluation_journeys': len(grouped),
        'model_metrics': model_metrics,
        'baseline_mae_seconds': baseline_metrics['mae_seconds'],
        'mae_improvement_over_baseline_pct': round(float(improvement), 1),
    }, indent=2))
    print(f'Evaluation saved to {json_path} and {csv_path}')


if __name__ == '__main__':
    main()
