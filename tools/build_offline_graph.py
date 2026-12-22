"""Pack an OSMnx GraphML road network into the compact file used by core/offline_router.py.

Example (re-download Bengaluru main roads, ~6 minutes):
    python tools/build_offline_graph.py --download --out data/processed/bengaluru_main_roads.json.gz
    python tools/build_offline_graph.py --graphml my_roads.graphml --out data/processed/bengaluru_main_roads.json.gz
"""
import argparse
import gzip
import json

import osmnx as ox

FILTER = ('["highway"~"motorway|motorway_link|trunk|trunk_link|primary|primary_link|'
          'secondary|secondary_link|tertiary|tertiary_link"]')


def pack(graph, place):
    index, nodes = {}, []
    for node, data in graph.nodes(data=True):
        index[node] = len(nodes)
        nodes.append([round(data["y"], 6), round(data["x"], 6)])
    names, name_index, edges, seen = [], {}, [], set()
    for u, v, data in graph.edges(data=True):
        key = (min(index[u], index[v]), max(index[u], index[v]), round(float(data.get("length", 0)), 1))
        if key in seen:  # walking ignores one-way rules, so keep one copy of each carriageway
            continue
        seen.add(key)
        name = data.get("name") or ""
        if isinstance(name, list):
            name = " / ".join(dict.fromkeys(name))
        if name not in name_index:
            name_index[name] = len(names)
            names.append(name)
        if "geometry" in data:
            coords = [[round(y, 6), round(x, 6)] for x, y in data["geometry"].coords]
        else:
            coords = [nodes[index[u]], nodes[index[v]]]
        edges.append([index[u], index[v], round(float(data.get("length", 0)), 1), name_index[name], coords[1:-1]])
    return {"place": place, "source": "OpenStreetMap contributors (ODbL), main roads: " + FILTER,
            "nodes": nodes, "names": names, "edges": edges}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--graphml")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--place", default="Bengaluru, Karnataka, India")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.download:
        graph = ox.graph_from_place(args.place, custom_filter=FILTER, simplify=True, retain_all=False)
    elif args.graphml:
        graph = ox.load_graphml(args.graphml)
    else:
        parser.error("Give --graphml or --download.")
    packed = pack(graph, args.place)
    with gzip.open(args.out, "wt", encoding="utf-8") as handle:
        json.dump(packed, handle, separators=(",", ":"))
    print(f"{len(packed['nodes'])} nodes, {len(packed['edges'])} edges -> {args.out}")


if __name__ == "__main__":
    main()
