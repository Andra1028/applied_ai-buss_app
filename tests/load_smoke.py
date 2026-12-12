"""Host-level concurrent smoke test for the running Docker web services."""

import json
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed


def get_json(url, timeout=10):
    started = time.perf_counter()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url, timeout=timeout) as response:
            payload = json.load(response)
            return response.status, payload, time.perf_counter() - started
    except urllib.error.HTTPError as error:
        return error.code, json.load(error), time.perf_counter() - started


def main():
    status, stops, _ = get_json("http://127.0.0.1:8080/api/stops")
    if status != 200 or not stops:
        raise SystemExit(f"Stops endpoint failed: {status} {stops}")

    prediction_url = None
    for stop in stops:
        query = urllib.parse.urlencode({"stop_id": stop["stop_id"]})
        candidate = f"http://127.0.0.1:8080/api/predict?{query}"
        candidate_status, _, _ = get_json(candidate)
        if candidate_status == 200:
            prediction_url = candidate
            break

    urls = ["http://127.0.0.1:8080/api/stops"]
    if prediction_url:
        urls.append(prediction_url)
    urls.append("http://127.0.0.1:8081/api/analytics")

    request_urls = [urls[index % len(urls)] for index in range(120)]
    results = []
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(get_json, url) for url in request_urls]
        for future in as_completed(futures):
            results.append(future.result())

    failures = [(status, payload) for status, payload, _ in results if status != 200]
    durations = [duration for _, _, duration in results]
    print(json.dumps({
        "requests": len(results),
        "concurrency": 4,
        "prediction_tested": prediction_url is not None,
        "failures": len(failures),
        "average_ms": round(statistics.mean(durations) * 1000, 1),
        "p95_ms": round(sorted(durations)[int(len(durations) * 0.95) - 1] * 1000, 1),
        "max_ms": round(max(durations) * 1000, 1),
    }))
    if failures:
        raise SystemExit(f"Request failures: {failures[:3]}")


if __name__ == "__main__":
    main()
