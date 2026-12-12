import logging
import os
import time
from datetime import datetime, timezone
import requests
from .core import connect, ensure_gtfs, parse_time, record, export_observations_csv

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
BASE = 'https://api.tranzy.ai/v1/opendata'


def sync_24b_topology(db, session):
    """Load Tranzy's live trip IDs and stop order for route 24B."""
    routes_response = session.get(BASE + '/routes', timeout=20)
    routes_response.raise_for_status()
    routes = [
        route for route in routes_response.json()
        if str(route.get('route_short_name', '')).strip().upper() == '24B'
    ]
    if not routes:
        raise ValueError('Linia 24B nu a fost gasita in endpoint-ul Tranzy /routes')

    route_ids = {str(route['route_id']) for route in routes}
    trips_response = session.get(BASE + '/trips', timeout=20)
    trips_response.raise_for_status()
    trips = [
        trip for trip in trips_response.json()
        if str(trip.get('route_id')) in route_ids
    ]
    if not trips:
        raise ValueError('Tranzy nu a returnat curse pentru linia 24B')

    trip_ids = {str(trip['trip_id']) for trip in trips}
    stop_times_response = session.get(BASE + '/stop_times', timeout=30)
    stop_times_response.raise_for_status()
    stop_times = [
        item for item in stop_times_response.json()
        if str(item.get('trip_id')) in trip_ids
    ]
    stop_ids = {str(item['stop_id']) for item in stop_times}

    stops_response = session.get(BASE + '/stops', timeout=30)
    stops_response.raise_for_status()
    stops = [
        stop for stop in stops_response.json()
        if str(stop.get('stop_id')) in stop_ids
    ]
    if not stop_times or not stops:
        raise ValueError('Tranzy nu a returnat ordinea si coordonatele statiilor 24B')

    with db:
        db.executemany(
            'INSERT OR REPLACE INTO trips(trip_id,route_id,direction_id) VALUES(?,?,?)',
            [(str(trip['trip_id']), str(trip['route_id']), str(trip.get('direction_id', ''))) for trip in trips],
        )
        db.executemany(
            'INSERT OR REPLACE INTO stops(stop_id,name,lat,lon) VALUES(?,?,?,?)',
            [(str(stop['stop_id']), stop['stop_name'], float(stop['stop_lat']), float(stop['stop_lon'])) for stop in stops],
        )
        db.executemany('DELETE FROM stop_times WHERE trip_id=?', [(trip_id,) for trip_id in trip_ids])
        db.executemany(
            'INSERT INTO stop_times(trip_id,stop_id,sequence) VALUES(?,?,?)',
            [(str(item['trip_id']), str(item['stop_id']), int(item['stop_sequence'])) for item in stop_times],
        )
    logging.info('Topologie Tranzy 24B sincronizata: %s curse, %s statii', len(trips), len(stops))


def main():
    key, agency = os.getenv('TRANZY_API_KEY'), os.getenv('TRANZY_AGENCY_ID')
    if not key or not agency:
        raise SystemExit('Configurați TRANZY_API_KEY și TRANZY_AGENCY_ID în .env')
    db = connect()
    export_observations_csv(db)
    session = requests.Session()
    session.headers.update({'X-API-KEY': key, 'X-Agency-Id': agency, 'Accept': 'application/json'})
    try:
        ensure_gtfs(db)
        sync_24b_topology(db, session)
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f'Initializarea datelor 24B a esuat: {exc}') from exc
    while True:
        try:
            response = session.get(BASE + '/vehicles', timeout=20)
            response.raise_for_status()
            vehicles = response.json()
            if not isinstance(vehicles, list):
                raise ValueError('Răspunsul /vehicles nu este o listă')
            count = 0
            matched = missing = stale = unchanged = invalid = 0
            trip_ids = {row[0] for row in db.execute('SELECT trip_id FROM trips')}
            with_trip = sum(bool(v.get('trip_id')) for v in vehicles if isinstance(v, dict))
            for v in vehicles:
                try:
                    trip = str(v.get('trip_id') or '')
                    # Only exact GTFS trip IDs can safely establish route and direction.
                    if trip not in trip_ids:
                        continue
                    matched += 1
                    vehicle = v.get('id') or v.get('vehicle_id')
                    stamp = v.get('timestamp') or v.get('updated_at') or v.get('last_updated')
                    lat, lon = v.get('latitude'), v.get('longitude')
                    if vehicle is None or stamp is None or lat is None or lon is None:
                        missing += 1
                        logging.warning('Vehicul 24B fără identificator, timestamp sau coordonate; ignorat')
                        continue
                    when = parse_time(stamp)
                    if abs((datetime.now(timezone.utc)-when).total_seconds()) > 3600:
                        stale += 1
                        logging.warning('Poziție prea veche sau în viitor: %s', vehicle)
                        continue
                    saved = record(db, 'real', str(vehicle), trip, when, float(lat), float(lon), v.get('speed'))
                    count += saved
                    unchanged += not saved
                except (TypeError, ValueError) as exc:
                    invalid += 1
                    logging.warning('Poziție invalidă: %s', exc)
            export_observations_csv(db)
            logging.info('Diagnostic: trip_id prezent=%s, potriviri GTFS 24B=%s, campuri lipsa=%s, timestamp expirat=%s, neschimbate sau vechi=%s, invalide=%s', with_trip, matched, missing, stale, unchanged, invalid)
            logging.info('Observații 24B noi: %s din %s vehicule', count, len(vehicles))
        except (requests.RequestException, ValueError, KeyError, OSError) as exc:
            logging.error('Colectare eșuată: %s', exc)
        time.sleep(max(10, int(os.getenv('POLL_SECONDS', '30'))))

if __name__ == '__main__':
    main()
