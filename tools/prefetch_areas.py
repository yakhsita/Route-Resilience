"""Download everything an area needs while you have a good connection, so it works offline later.

Runs the full City roads analysis (OpenStreetMap roads, network resilience, imagery, U-Net, change)
for each area and keeps the results and downloads in data/areas/ and data/cache/. Afterwards the
analyser, the planner's route analysis and the case studies open these areas without internet.

    python -m tools.prefetch_areas                       # the demo areas (Koramangala + the three case studies)
    python -m tools.prefetch_areas --area 12.9716 77.5946 1000 "MG Road"
"""
import argparse
import sys
import time

from core.area_analysis import Job, load_result

CASE_RELEASES = (20365, 43291)  # the two Wayback releases the Bengaluru case-study maps show
DEMO_AREAS = [
    # (lat, lon, radius_m, name, releases)
    (12.9352, 77.6245, 1000, "Koramangala, Bengaluru", None),
    (12.93150, 77.62275, 600, "Ejipura flyover works on Mahayogi Vemana Road", CASE_RELEASES),
    (12.93845, 77.62985, 600, "Inner Ring Road deck at Sony World Junction", CASE_RELEASES),
    # Nepal case: before (13 Jan 2024) and after (5 Feb 2025) the 28 Sep 2024 Nakkhu flood
    (27.65250, 85.31000, 600, "Nakkhu river flood, Kathmandu Valley, Sept 2024", (20337, 25285)),
]


def run(lat, lon, radius, name, releases=None):
    job = Job(lat, lon, radius, name, True, releases)
    started = time.time()
    print(f"\n{name} ({lat}, {lon}, {radius} m)")
    job.run()
    for step in job.steps:
        print(f"  {step['state']:8} {step['label']}" + (f": {step['detail']}" if step["detail"] else ""))
    result = load_result(job.area)
    ok = job.state == "done" and result is not None
    print(f"  -> {'saved' if ok else 'FAILED: ' + str(job.error)} in {time.time() - started:.0f} s")
    return ok


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--area", nargs=4, action="append", metavar=("LAT", "LON", "RADIUS_M", "NAME"),
                        help="an extra area to download (repeatable); without it, the demo areas")
    args = parser.parse_args(argv)
    areas = [(float(a), float(b), int(r), n, None) for a, b, r, n in args.area] if args.area else DEMO_AREAS
    results = [run(*area) for area in areas]
    print(f"\n{sum(results)} of {len(results)} areas ready for offline use.")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
