# Bengaluru case studies

Three road disruptions in Koramangala, Bengaluru. Each is shown in the app (**Case studies**) on two dated satellite images, with the route before and after the road becomes unusable. Routes are computed live on the project's OpenStreetMap road graph of Koramangala (`data/raw/koramangala_roads.graphml`, 2,109 intersections, 5,315 directed segments) using Dijkstra shortest paths.

## Imagery

| Role | Esri Wayback release | Capture date at these sites | Sensor / resolution |
|---|---|---|---|
| Before | 20365 (published 17 May 2017) | **5 Feb 2016** | DigitalGlobe, 0.46 m |
| After | 43291 (published 29 Oct 2026) | **8 Jan 2026** | Vantor, 0.5 m |

Capture dates come from the Esri World Imagery metadata service, queried at all three case locations (same scenes at each). Wayback release dates are when Esri published a basemap, not when it was captured; the table uses capture dates. The two scenes are not perfectly co-registered, so buildings can appear slightly shifted between them.

## Case 1: Ejipura flyover works on Mahayogi Vemana Road

- **Where:** Mahayogi Vemana Road, Koramangala 3rd Block, Bengaluru 560034 (Sony World Junction to Kendriya Sadan, past St John's Medical College Hospital)
- **What changed:** The Ejipura–Kendriya Sadan elevated corridor (2.5 km, four lanes) runs above this road. Work began in 2017 with a 2019 target and has been repeatedly delayed by land acquisition and contractor disputes. The 2016 image shows the road at grade; the 2026 image shows the elevated deck along it.
- **How it is modelled:** All mapped segments of Mahayogi Vemana Road between Sony World Junction and St John's (bounding box 12.927–12.936 N, 77.619–77.6265 E), both directions, treated as unusable. In reality some lanes stay open, so this is a worst case.
- **Trip:** Sony World Junction → Kendriya Sadan
- **Result:** 1.72 km → 2.66 km (**+55%**), rerouted via 5th Cross Road, 16th C Main Road and 8th Main Road.
- **Sources:**
  - [Citizen Matters: elevated road from Sony World to Kendriya Sadan](https://citizenmatters.in/articles/elevated-road-from-sony-world-to-kendriya-sadan-to-be-built-soon)
  - [The News Minute: delays and disputes on the Ejipura flyover](https://www.thenewsminute.com/karnataka/delays-debt-disputes-inside-the-saga-of-bengalurus-ejipura-flyover)

## Case 2: Inner Ring Road deck at Sony World Junction

- **Where:** Inner Ring Road, Ejipura, Bengaluru 560047
- **What changed:** East of Sony World Junction the same corridor lifts over Inner Ring Road toward Ejipura. The 2016 image shows an open signalised junction; the 2026 image shows the deck spanning it.
- **How it is modelled:** The at-grade Inner Ring Road from the junction to Ejipura (12.9374–12.9395 N, 77.6272–77.6325 E), both directions, treated as unusable during deck work.
- **Trip:** Koramangala 4th Block → Ejipura
- **Result:** 1.10 km → 1.44 km (**+32%**), rerouted via 8th Main Road, 15th Main Road and 80 Feet Road.
- **Sources:**
  - [Deccan Herald: half-built Ejipura flyover](https://www.deccanherald.com/india/karnataka/bengaluru/half-built-much-delayed-ejipura-flyover-to-open-only-in-2022-969706.html)
  - [The News Minute: Koramangala residents protest delays](https://www.thenewsminute.com/amp/story/karnataka/residents-bengaluru-s-koramangala-protest-demanding-completion-ejipura-flyover-172606)

## Case 3: What if Srinivagilu Main Road floods? (scenario)

- **Where:** Srinivagilu Main Road, Ejipura, Bengaluru 560047
- **Status:** A planning drill, not a recorded event. The satellite pair shows the corridor's surroundings, not water.
- **Why this road:** It ranks #2 in the project's criticality analysis (`data/processed/koramangala_criticality.json`): closing it cut off 1 of 100 sampled trips and added 2.76 km of total detour.
- **How it is modelled:** The whole mapped road (12.9375–12.946 N, 77.620–77.632 E), both directions, impassable.
- **Trip:** Srinivagilu (north end) → Sony World Junction
- **Result:** about **+46%** detour.

## U-Net road extraction at the case sites

Clicking **Extract roads here** on each case runs the trained U-Net (see `doc/ml_integration.md`) on the same two Wayback releases the case maps show:

- release 20365: captured 5 Feb 2016, GeoEye-1, 0.46 m
- release 43291: captured 8 Jan 2026, Vantor, 0.5 m

The area is a 600 m circle around each site. The model was not told where the flyover is.

| Case | Road | Length of OSM centreline in the area | Road seen by the U-Net, 2016 | Road seen, 2026 |
|---|---|---|---|---|
| 1 | Mahayogi Vemana Road | 2.55 km (both carriageways) | 66 % | 51 % |
| 2 | Inner Ring Road | 3.65 km | 55 % | 37 % |
| 3 | Srinivagilu Main Road (no structure built) | 2.11 km | 83 % | 83 % |

The two roads now under the elevated deck lose visibility; the control road does not.

The 1 km Koramangala analysis (newest clear capture vs 11 Jan 2013) independently listed these stretches among its "no longer visible" links:

- Inner Ring Road near Sony World Junction: visible on 100 % of the stretch in 2013, 0 % in 2026
- Mahayogi Vemana Road: 91 % → 16 %

These are observations of pixels: a deck, shade or parked vehicles can hide a road that is still open underneath. They support the dated-imagery comparison; they are not closure records.

## Reproducing the numbers

The app computes each case on demand:

1. `POST /api/simulation/road-edges` with the road name and bounding box returns the closed directed edges.
2. `POST /api/simulation/route` with the trip endpoints and those edges returns the baseline and rerouted paths.

Distances can shift slightly if the road graph is regenerated from newer OpenStreetMap data.

## Limitations

- Routes are shortest paths on the OSM graph, not recorded traffic diversions.
- Closures are modelled as full closures of the mapped carriageway.
- Imagery shows physical change (the deck), not lane availability on a given day.
