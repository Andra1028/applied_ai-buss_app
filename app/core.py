import csv
import io
import math
import os
import sqlite3
import time
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

DATA = Path(os.getenv('DATA_DIR', 'data'))
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / 'bus.sqlite3'
LOCAL = ZoneInfo('Europe/Bucharest')
GTFS_URL = os.getenv('GTFS_URL', 'https://external.gtfs.ro/cluj/CLUJ.zip')


def connect():
    db = sqlite3.connect(DB, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript('''CREATE TABLE IF NOT EXISTS observations (
      id INTEGER PRIMARY KEY, source TEXT NOT NULL, vehicle_id TEXT NOT NULL,
      journey_id TEXT NOT NULL, trip_id TEXT NOT NULL, observed_at TEXT NOT NULL,
      lat REAL NOT NULL, lon REAL NOT NULL, elapsed_s REAL NOT NULL,
      distance_m REAL NOT NULL, speed_kmh REAL, nearest_stop_id TEXT,
      nearest_stop_sequence INTEGER, nearest_stop_distance_m REAL,
      weekday INTEGER NOT NULL, hour INTEGER NOT NULL, temperature_c REAL,
      precipitation_mm REAL, UNIQUE(source, vehicle_id, observed_at));
      CREATE INDEX IF NOT EXISTS obs_journey ON observations(source, journey_id, observed_at);
      CREATE TABLE IF NOT EXISTS trips (trip_id TEXT PRIMARY KEY, route_id TEXT, direction_id TEXT);
      CREATE TABLE IF NOT EXISTS stops (stop_id TEXT PRIMARY KEY, name TEXT, lat REAL, lon REAL);
      CREATE TABLE IF NOT EXISTS stop_times (trip_id TEXT, stop_id TEXT, sequence INTEGER, PRIMARY KEY(trip_id, sequence));
      CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
    ''')
    return db


def connect_readonly():
    """Open a lightweight read connection without schema writes or WAL changes."""
    if not DB.exists():
        return connect()
    db = sqlite3.connect(f'file:{DB.as_posix()}?mode=ro', uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA query_only=ON')
    return db


def export_observations_csv(db, source='real'):
    """Atomically publish a complete CSV snapshot from the committed database."""
    if source not in ('real', 'synthetic'):
        raise ValueError('Unknown observation source')
    destination = DATA / f'{source}_observations.csv'
    cursor = db.execute('SELECT * FROM observations WHERE source=? ORDER BY id', (source,))
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='',
                                         dir=DATA, prefix=f'.{source}-', suffix='.tmp',
                                         delete=False) as stream:
            temporary = Path(stream.name)
            writer = csv.writer(stream)
            writer.writerow([column[0] for column in cursor.description])
            writer.writerows(cursor)
        os.replace(temporary, destination)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return destination


def distance(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    x = math.sin((p2-p1)/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(math.radians(d-b)/2)**2
    return 12742000 * math.asin(min(1, math.sqrt(x)))


def read_gtfs(db, path=None):
    if path is None:
        response = requests.get(GTFS_URL, timeout=90)
        response.raise_for_status()
        content = io.BytesIO(response.content)
    else:
        content = path
    with zipfile.ZipFile(content) as z:
        def rows(name):
            return list(csv.DictReader(io.TextIOWrapper(z.open(name), encoding='utf-8-sig', newline='')))
        routes = {r['route_id'] for r in rows('routes.txt') if r['route_short_name'].strip().upper() == '24B'}
        if not routes:
            raise ValueError('GTFS nu conține linia 24B')
        trips = [r for r in rows('trips.txt') if r['route_id'] in routes]
        ids = {r['trip_id'] for r in trips}
        times = [r for r in rows('stop_times.txt') if r['trip_id'] in ids]
        stop_ids = {r['stop_id'] for r in times}
        stops = [r for r in rows('stops.txt') if r['stop_id'] in stop_ids]
        if not trips or not times or not stops:
            raise ValueError('GTFS 24B nu conține curse și stații complete')
        with db:
            db.execute('DELETE FROM trips'); db.execute('DELETE FROM stop_times'); db.execute('DELETE FROM stops')
            db.executemany('INSERT INTO trips VALUES(?,?,?)', [(r['trip_id'], r['route_id'], r.get('direction_id', '')) for r in trips])
            db.executemany('INSERT INTO stops VALUES(?,?,?,?)', [(r['stop_id'], r['stop_name'], float(r['stop_lat']), float(r['stop_lon'])) for r in stops])
            db.executemany('INSERT INTO stop_times VALUES(?,?,?)', [(r['trip_id'], r['stop_id'], int(r['stop_sequence'])) for r in times])
            db.execute("INSERT OR REPLACE INTO meta VALUES('gtfs_updated',?)", (datetime.now(timezone.utc).isoformat(),))


def ensure_gtfs(db):
    if not db.execute('SELECT 1 FROM trips LIMIT 1').fetchone():
        read_gtfs(db, os.getenv('GTFS_PATH') or None)


def trip_stops(db, trip_id):
    return db.execute('SELECT s.*, st.sequence FROM stop_times st JOIN stops s USING(stop_id) WHERE st.trip_id=? ORDER BY st.sequence', (trip_id,)).fetchall()


def parse_time(value):
    if isinstance(value, (int, float)) or str(value).isdigit():
        n = float(value)
        return datetime.fromtimestamp(n / 1000 if n > 1e11 else n, timezone.utc)
    dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if dt.tzinfo is None:
        raise ValueError('Timestamp fără fus orar')
    return dt.astimezone(timezone.utc)


def record(db, source, vehicle, trip_id, when, lat, lon, speed=None, weather=(None, None)):
    stops = trip_stops(db, trip_id)
    if not stops:
        return False
    previous = db.execute('SELECT * FROM observations WHERE source=? AND vehicle_id=? ORDER BY observed_at DESC LIMIT 1', (source, vehicle)).fetchone()
    if previous and when <= parse_time(previous['observed_at']):
        return False
    if previous and lat == previous['lat'] and lon == previous['lon']:
        return False
    gap = (when - parse_time(previous['observed_at'])).total_seconds() if previous else 0
    # A long gap or a change of scheduled trip starts a new observed journey.
    reset = not previous or previous['trip_id'] != trip_id or gap > 1800
    step = distance(previous['lat'], previous['lon'], lat, lon) if previous and not reset else 0
    if not reset and (step > 3000 or (gap and step / gap > 40)):
        reset, step = True, 0
    journey = f'{source}:{vehicle}:{when.isoformat()}' if reset else previous['journey_id']
    elapsed = 0 if reset else previous['elapsed_s'] + gap
    traveled = 0 if reset else previous['distance_m'] + step
    nearest = min(stops, key=lambda s: distance(lat, lon, s['lat'], s['lon']))
    d = distance(lat, lon, nearest['lat'], nearest['lon'])
    local = when.astimezone(LOCAL)
    with db:
        db.execute('''INSERT OR IGNORE INTO observations(source,vehicle_id,journey_id,trip_id,observed_at,lat,lon,elapsed_s,distance_m,speed_kmh,nearest_stop_id,nearest_stop_sequence,nearest_stop_distance_m,weekday,hour,temperature_c,precipitation_mm) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                   (source, str(vehicle), journey, trip_id, when.isoformat(), lat, lon, elapsed, traveled, speed, nearest['stop_id'], nearest['sequence'], d, local.weekday(), local.hour, *weather))
    return True
