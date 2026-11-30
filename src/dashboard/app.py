
"""
Route Resilience Dashboard — Version 0.1

Run:
python -m streamlit run src/dashboard/app.py
"""

import requests
import folium
import streamlit as st
from streamlit_folium import st_folium

API = "http://127.0.0.1:8000"

st.set_page_config(
    page_title="Route Resilience",
    page_icon="🗺️",
    layout="wide",
    initial_sidebar_state="collapsed",
)


@st.cache_data
def get_network():
    response = requests.get(
        f"{API}/network/roads", timeout=30
    )
    response.raise_for_status()
    return response.json()


@st.cache_data
def get_summary():
    response = requests.get(
        f"{API}/network/summary", timeout=30
    )
    response.raise_for_status()
    return response.json()


def request_route(start, destination, closures=None):
    response = requests.post(
        f"{API}/route",
        json={
            "start": start,
            "destination": destination,
            "closed_edges": closures or [],
        },
        timeout=60,
    )
    response.raise_for_status()
    return response.json()


def draw_geojson(map_object, geojson, color, weight=5):
    if geojson and geojson.get("features"):
        folium.GeoJson(
            geojson,
            style_function=lambda feature: {
                "color": color,
                "weight": weight,
                "opacity": 0.9,
            },
        ).add_to(map_object)


def make_map(network, result=None):
    road_map = folium.Map(
        location=[12.935, 77.625],
        zoom_start=14,
        tiles="OpenStreetMap",
        control_scale=True,
    )

    folium.GeoJson(
        network,
        name="OSM road network",
        style_function=lambda feature: {
            "color": "#94A3B8",
            "weight": 1.5,
            "opacity": 0.65,
        },
    ).add_to(road_map)

    if result:
        draw_geojson(
            road_map,
            result["original_geometry"],
            "#2563EB",
            5,
        )

        draw_geojson(
            road_map,
            result["alternative_geometry"],
            "#16A34A",
            4,
        )

        for edge in result["closed_edges"]:
            folium.PolyLine(
                locations=[
                    [lat, lon]
                    for lon, lat in edge["geometry"]
                ],
                color="#DC2626",
                weight=7,
                tooltip="Simulated road closure",
            ).add_to(road_map)

    for name, color in [
        ("start", "blue"),
        ("destination", "red"),
    ]:
        point = st.session_state.get(name)

        if point:
            folium.Marker(
                [point["lat"], point["lon"]],
                tooltip=name.title(),
                icon=folium.Icon(color=color),
            ).add_to(road_map)

    selected_road = st.session_state.get("selected_road")

    if selected_road:
        folium.PolyLine(
            locations=[
                [lat, lon]
                for lon, lat in selected_road["geometry"]
            ],
            color="#F59E0B",
            weight=8,
            tooltip="Selected road — confirm closure",
        ).add_to(road_map)

    folium.LayerControl().add_to(road_map)

    return road_map


for name in ("start", "destination", "result"):
    if name not in st.session_state:
        st.session_state[name] = None

if "selection_mode" not in st.session_state:
    st.session_state.selection_mode = "start"

if "closures" not in st.session_state:
    st.session_state.closures = []

if "selected_road" not in st.session_state:
    st.session_state.selected_road = None

if "last_road_click" not in st.session_state:
    st.session_state.last_road_click = None

st.title("🗺️ Route Resilience")
st.caption(
    "Occlusion-Robust Road Extraction & "
    "Graph-Theoretic Criticality Analysis"
)

try:
    summary = get_summary()
    network = get_network()
except requests.RequestException as exc:
    st.error(
        "Cannot connect to FastAPI. "
        "Start the backend on port 8000."
    )
    st.stop()

c1, c2, c3, c4 = st.columns(4)

c1.metric("Intersections", summary["nodes"])
c2.metric("Directed Road Edges", summary["directed_edges"])
c3.metric("Network Type", summary["graph_type"])
c4.metric("Study Area", summary["study_area"])

st.subheader("Interactive Route & Closure Simulation")
st.info(
    "Live incident feed not connected. Road closures in this simulator are hypothetical."
)

mode = st.radio(
    "Map click action",
    options=("start", "destination", "close road"),
    key="selection_mode",
    horizontal=True,
)

road_map = make_map(
    network, st.session_state.result
)

map_data = st_folium(
    road_map,
    height=520,
    width=None,
    key="route_map",
    returned_objects=["last_clicked"],
)

clicked = map_data.get("last_clicked") if map_data else None


if clicked:
    new_point = {
        "lat": clicked["lat"],
        "lon": clicked["lng"],
    }

    if mode == "close road":
        # Avoid repeating the same map click
        if (
            st.session_state.get("last_road_click")
            != new_point
        ):
            try:
                response = requests.post(
                    f"{API}/network/nearest-road",
                    json=new_point,
                    timeout=30,
                )
                response.raise_for_status()

                st.session_state.selected_road = (
                    response.json()
                )
                st.session_state.last_road_click = (
                    new_point
                )

                st.rerun()

            except requests.RequestException as exc:
                st.error(
                    f"Road selection failed: {exc}"
                )

    elif mode in ("start", "destination"):
        if st.session_state[mode] != new_point:
            st.session_state[mode] = new_point
            st.session_state.result = None
            st.session_state.closures = []
            st.session_state.selected_road = None
            st.rerun()


selected_road = st.session_state.selected_road

if selected_road:
    st.subheader("Selected Road Segment")

    st.write(
        "**Road:**",
        selected_road["road_name"],
    )

    st.write(
        "**Segment ID:**",
        selected_road["segment_id"],
    )

    st.write(
        "**Direction:**",
        selected_road["direction"],
    )

    st.write(
        "**Distance from click:**",
        f"{selected_road['distance_from_click_m']:.1f} m",
    )

    reverse_edges = selected_road.get("reverse_edges", [])
    direction_options = ["Selected direction only"]
    if reverse_edges:
        direction_options.append(
            "Both directions ({} reverse edge{})".format(
                len(reverse_edges),
                "" if len(reverse_edges) == 1 else "s",
            )
        )
    direction_key = "closure_direction_{}".format(
        selected_road["segment_id"]
    )
    st.radio(
        "Closure direction",
        options=direction_options,
        key=direction_key,
        horizontal=True,
        help="Both directions closes the selected edge and every mapped reverse edge between the same junctions.",
    )

    if st.button(
        "Confirm Road Closure",
        type="primary",
        use_container_width=True,
    ):
        if not (st.session_state.start and st.session_state.destination):
            st.warning("Select start and destination before confirming a closure.")
        else:
            edge = {
                "u": selected_road["u"],
                "v": selected_road["v"],
                "key": selected_road["key"],
            }
            new_closures = list(st.session_state.closures)
            closure_edges = [edge]
            if (
                st.session_state[direction_key] != "Selected direction only"
            ):
                closure_edges.extend(reverse_edges)
            for closure_edge in closure_edges:
                if closure_edge not in new_closures:
                    new_closures.append(closure_edge)
            try:
                result = request_route(
                    st.session_state.start,
                    st.session_state.destination,
                    new_closures,
                )
                st.session_state.closures = new_closures
                st.session_state.result = result
                st.session_state.selected_road = None
                st.rerun()
            except requests.RequestException as exc:
                st.error(str(exc))



left, right = st.columns(2)

with left:
    st.write("**Start:**", st.session_state.start)
    st.write(
        "**Destination:**",
        st.session_state.destination,
    )

    if st.button(
        "Calculate Shortest Route",
        type="primary",
        use_container_width=True,
    ):
        if not (
            st.session_state.start
            and st.session_state.destination
        ):
            st.warning(
                "Select both locations on the map."
            )
        else:
            try:
                st.session_state.closures = []
                st.session_state.result = request_route(
                    st.session_state.start,
                    st.session_state.destination,
                )
                st.rerun()
            except requests.RequestException as exc:
                st.error(str(exc))

with right:
    if st.button(
        "Reset Simulation",
        use_container_width=True,
    ):
        st.session_state.start = None
        st.session_state.destination = None
        st.session_state.result = None
        st.session_state.closures = []
        st.session_state.selected_road = None
        st.session_state.last_road_click = None
        st.rerun()


result = st.session_state.result

if result and (
    result["start_node"] == result["destination_node"]
):
    st.warning(
        "Start and destination snapped to the same "
        "road intersection. Please choose locations "
        "farther apart."
    )

if result:
    st.divider()
    st.subheader("Route Analysis")

    a, b, c = st.columns(3)

    a.metric(
        "Original Distance",
        f"{result['original_distance_m']/1000:.2f} km",
    )

    if result["reachable"]:
        b.metric(
            "Alternative Distance",
            f"{result['alternative_distance_m']/1000:.2f} km",
        )
        detour = result.get("detour_percent")
        c.metric(
            "Detour",
            f"{detour:.2f}%" if detour is not None else "N/A",
        )
    else:
        b.error("Destination unreachable")
        c.metric("Detour", "N/A")

    st.subheader("Simulate Road Closures")

    if st.session_state.closures:
        st.caption("Confirmed closures in this hypothetical scenario")
        for index, edge in enumerate(st.session_state.closures):
            closure_columns = st.columns([5, 1])
            closure_columns[0].write(
                f"{edge['u']} → {edge['v']} (key {edge['key']})"
            )
            if closure_columns[1].button(
                "Undo",
                key=f"undo_closure_{index}",
                use_container_width=True,
            ):
                remaining = [
                    item
                    for item_index, item in enumerate(st.session_state.closures)
                    if item_index != index
                ]
                try:
                    updated_result = request_route(
                        st.session_state.start,
                        st.session_state.destination,
                        remaining,
                    )
                    st.session_state.closures = remaining
                    st.session_state.result = updated_result
                    st.rerun()
                except requests.RequestException as exc:
                    st.error(f"Could not undo closure: {exc}")

    route_edges = result["route_edges"]

    edge_lookup = {
        f"{e['u']} → {e['v']} (key {e['key']})": e
        for e in route_edges
    }

    selected = st.multiselect(
        "Choose directed road segments to close",
        options=list(edge_lookup),
        help=(
            "Version 0.1 selects road segments from "
            "the original shortest route."
        ),
    )

    if st.button(
        "Simulate Selected Closures",
        use_container_width=True,
    ):
        try:
            closures = [
                edge_lookup[label]
                for label in selected
            ]

            st.session_state.closures = closures
            st.session_state.result = request_route(
                st.session_state.start,
                st.session_state.destination,
                closures,
            )
            st.rerun()

        except requests.RequestException as exc:
            st.error(str(exc))

st.caption(
    "All closures in this simulator are hypothetical and are not verified real-world incidents. "
    "Road geometry comes from OpenStreetMap. "
    "This prototype does not provide live navigation."
)
