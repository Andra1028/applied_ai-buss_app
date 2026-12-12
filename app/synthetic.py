import os
import random
from datetime import datetime, timedelta, timezone
from .core import connect, ensure_gtfs, trip_stops, record


def main():
    rng = random.Random(int(os.getenv('SYNTHETIC_SEED', '42')))
    db = connect(); ensure_gtfs(db)
    trips = [r[0] for r in db.execute('SELECT trip_id FROM trips')]
    start = datetime.now(timezone.utc) - timedelta(days=int(os.getenv('SYNTHETIC_DAYS', '21')))
    count = 0
    for j in range(int(os.getenv('SYNTHETIC_JOURNEYS', '200'))):
        trip = rng.choice(trips); stops = trip_stops(db, trip)
        if len(stops) < 2: continue
        when = start + timedelta(minutes=j * 90)
        vehicle = f'synthetic-{j}'
        for a, b in zip(stops, stops[1:]):
            steps = rng.randint(4, 8)
            for i in range(steps):
                frac = i / steps
                lat = a['lat'] + frac * (b['lat'] - a['lat'])
                lon = a['lon'] + frac * (b['lon'] - a['lon'])
                count += record(db, 'synthetic', vehicle, trip, when, lat, lon, rng.uniform(8, 25))
                when += timedelta(seconds=rng.randint(15, 40))
        last = stops[-1]
        count += record(db, 'synthetic', vehicle, trip, when, last['lat'], last['lon'], 0)
    print(f'Înregistrări sintetice noi: {count}')

if __name__ == '__main__': main()
