# Case studies

Three road disruptions: two in Koramangala, Bengaluru, and a recorded flood in Lalitpur, Nepal (case 3). Each is shown in the app (**Case studies**) on two dated satellite images, with the route before and after the road becomes unusable. Routes are computed live on the project's OpenStreetMap road graph of Koramangala (`data/raw/koramangala_roads.graphml`, 2,109 intersections, 5,315 directed segments) using Dijkstra shortest paths. The Nepal case uses a second graph, `data/raw/nakkhu_roads.graphml` (Lalitpur, 2,315 intersections, 5,625 directed segments), selected with `region: "nakkhu"`.

## Imagery (Bengaluru cases)

| Role | Esri Wayback release | Capture date at these sites | Sensor / resolution |
|---|---|---|---|
| Before | 20365 (published 17 May 2017) | **5 Feb 2016** | DigitalGlobe, 0.46 m |
| After | 43291 (published 29 Oct 2026) | **8 Jan 2026** | Vantor, 0.5 m |

Capture dates come from the Esri World Imagery metadata service, queried at the two Bengaluru case locations (same scenes at each). Wayback release dates are when Esri published a basemap, not when it was captured; the table uses capture dates. The two scenes are not perfectly co-registered, so buildings can appear slightly shifted between them.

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

## Case 3: Nakkhu river flood, Kathmandu Valley, September 2024

- **Where:** Nakkhu Khola Corridor Marg, Nakkhudol, Lalitpur-14, Nepal: the road along the Nakkhu river, from Naya Nagar (Lalitpur-13) south to Kantipur Colony.
- **What happened:** On 27–28 September 2024 record rain over the Kathmandu Valley flooded the Nakkhu, Bagmati, Karmanasha and Godavari rivers, inundating Nakkhu, Balkumari and Gwarko in Lalitpur. The corridor road went under water and mud, and houses beside it became uninhabitable. A week later streets in Nakkhu and Bagdol were still clogged with mud.
- **Imagery:** before, Wayback release 20337, captured **13 Jan 2024** (Maxar WorldView-2, 0.5 m); after, release 25285, captured **5 Feb 2025** (Maxar Legion, 0.34 m), the first capture after the flood. Same capture dates at the centre and both trip ends. The after image shows the aftermath four months on, not standing water.
- **How it is modelled:** The whole mapped Nakkhu Khola Corridor Marg (27.641–27.664 N, 85.305–85.315 E), both directions, impassable, as on the days of the flood. The app draws it as standing water.
- **Trip:** Naya Nagar, Dibya Nagar Marg → Kantipur Colony
- **Result:** 2.35 km → 2.84 km (**+21%**), rerouted east via Prabhawati Marg and Kusunti Kumar Pith Marg.
- **Why it matters:** It is a recorded disaster, not a drill, and it shows the method carries to another city: a stored road graph, dated imagery and the same closure test.
- **Sources:**
  - [Ratopati: Nakkhu Corridor area left in ruins after floods](https://english.ratopati.com/story/35145)
  - [The Kathmandu Post: life a struggle for Nakkhu flood victims as mud clogs streets](https://kathmandupost.com/national/2024/10/04/life-a-struggle-for-nakkhu-flood-victims-as-mud-clogs-streets)
  - [The Kathmandu Post: swollen rivers inundate settlements in Kathmandu Valley](https://kathmandupost.com/visual-stories/2024/09/28/swollen-rivers-inundate-settlements-in-kathmandu-valley)
  - [Onlinekhabar: Nakkhu flood devastates settlements ahead of festive season](https://english.onlinekhabar.com/nakkhu-flood-devastates-settlements-ahead-of-festive-season.html)

## U-Net road extraction at the case sites

Clicking **Extract roads here** on each case runs the trained U-Net (see `doc/ml_integration.md`) on the same two Wayback releases the case maps show. For the Bengaluru cases:

- release 20365: captured 5 Feb 2016, GeoEye-1, 0.46 m
- release 43291: captured 8 Jan 2026, Vantor, 0.5 m

The area is a 600 m circle around each site. The model was not told where the flyover is.

| Case | Road | Length of OSM centreline in the area | Road seen by the U-Net, before | Road seen, after |
|---|---|---|---|---|
| 1 | Mahayogi Vemana Road | 2.55 km (both carriageways) | 66 % | 51 % |
| 2 | Inner Ring Road | 3.65 km | 55 % | 37 % |
| 3 | Nakkhu Khola Corridor Marg (Nepal; Jan 2024 → Feb 2025) | 1.85 km | 31 % | 25 % |

Both roads now under the elevated deck lose visibility.

At Nakkhu the model was run outside the city it was trained on, and it agrees much less with OpenStreetMap (relaxed F1 0.39, against about 0.74 in Bengaluru). The small drop on the corridor (31 % → 25 %) is consistent with flood debris and bank scour, but it is weak evidence; the case rests on the news record and the reroute.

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
- Imagery shows physical change (the deck, flood damage), not lane availability on a given day.
- The Nakkhu after image is four months after the flood; the Wayback archive has no capture between the flood and 5 Feb 2025.
