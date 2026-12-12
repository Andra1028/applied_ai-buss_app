import os, tempfile, zipfile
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
print('OK: GTFS filtering, dedup per vehicle, synthetic generation and training')
