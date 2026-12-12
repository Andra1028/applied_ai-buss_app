import os, tempfile, zipfile, json
from pathlib import Path
root = tempfile.mkdtemp(prefix='bus-test-')
os.environ['DATA_DIR'] = root
os.environ['DATA_SOURCE'] = 'synthetic'
os.environ['MODEL_LABEL'] = 'test'
os.environ['SYNTHETIC_JOURNEYS'] = '12'
from app.core import connect, read_gtfs, record, export_observations_csv
from datetime import datetime, timedelta, timezone
z = Path(root) / 'gtfs.zip'
with zipfile.ZipFile(z, 'w') as f:
    f.writestr('routes.txt', 'route_id,route_short_name\nr,24B\nother,2\n')
    f.writestr('trips.txt', 'route_id,trip_id,direction_id\nr,t,0\nother,x,0\n')
    f.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\na,A,46.77,23.58\nb,B,46.77,23.59\nc,C,46.77,23.60\n')
    f.writestr('stop_times.txt', 'trip_id,stop_id,stop_sequence\nt,a,1\nt,b,2\nt,c,3\n')
db=connect(); read_gtfs(db,z)
now=datetime.now(timezone.utc)
assert record(db,'real','v','t',now,46.77,23.58)
assert not record(db,'real','v','t',now+timedelta(seconds=30),46.77,23.58)
assert record(db,'real','v2','t',now,46.77,23.58)
import csv
csv_path = export_observations_csv(db)
with csv_path.open(encoding='utf-8', newline='') as f:
    rows = list(csv.DictReader(f))
assert len(rows) == 2 and {r['vehicle_id'] for r in rows} == {'v', 'v2'}
assert all(r['source'] == 'real' for r in rows)

from app.synthetic import main as synth
synth()
from app.train import main as train
train()
assert (Path(root)/'models/test.joblib').exists()

# Add a complete journey after training. The evaluator must treat it as unseen,
# out-of-time data and keep row-level predictions auditable.
later = datetime.now(timezone.utc) + timedelta(minutes=1)
assert record(db, 'synthetic', 'eval-v', 't', later, 46.77, 23.58, 12)
assert record(db, 'synthetic', 'eval-v', 't', later + timedelta(seconds=60), 46.77, 23.59, 12)
assert record(db, 'synthetic', 'eval-v', 't', later + timedelta(seconds=120), 46.77, 23.60, 12)
from app.evaluate import main as evaluate
evaluate()
evaluation = json.loads((Path(root)/'evaluations/test_evaluation.json').read_text(encoding='utf-8'))
assert evaluation['evaluation_type'] == 'out_of_time_post_training_journeys'
assert evaluation['evaluation_journeys'] == 1
assert evaluation['evaluation_examples'] == 3
assert 'mae_seconds' in evaluation['model_metrics']
assert (Path(root)/'evaluations/test_predictions.csv').exists()
print('OK: GTFS filtering, dedup, synthetic generation, training and out-of-time evaluation')
