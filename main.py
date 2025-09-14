import pandas as pd
import folium
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse
from pathlib import Path
from shapely.geometry import Point, Polygon
import os
from typing import Optional

app = FastAPI()

CSV_PATH = Path("geo_locations_astana_with_address_hackathon.csv")

_cache = {}


def filter_points_in_polygon(df: pd.DataFrame, polygon: Polygon) -> pd.DataFrame:
    """Keep only points inside the polygon"""
    mask = df.apply(lambda row: polygon.contains(Point(row["lat"], row["lng"])), axis=1)
    return df[mask]


def parse_polygon_coords(coords_str: str) -> list[list[float]]:
    """Parse polygon coordinates from string format"""
    try:
        return [
            [float(lat), float(lng)] for lat, lng in (pair.split(",") for pair in coords_str.split(";"))
        ]
    except Exception:
        raise ValueError("Invalid coords format. Use 'lat,lng;lat,lng;lat,lng'")


def generate_map(df: pd.DataFrame, polygon_coords: Optional[list[list[float]]], mode: str, connect: bool):
    if df.empty:
        return "<h3>No data to display</h3>"

    m = folium.Map(location=[df["lat"].mean(), df["lng"].mean()], zoom_start=12)

    if mode == "heatmap":
        from folium.plugins import HeatMap
        HeatMap(df[["lat", "lng"]].values, radius=10, blur=15).add_to(m)
    elif mode == "dots":
        coords = df[["lat", "lng"]].values.tolist()

        for lat, lng in coords:
            folium.CircleMarker(
                location=[lat, lng],
                radius=3,
                color="blue",
                fill=True,
                fill_opacity=0.7,
            ).add_to(m)

        if connect and len(coords) > 1:
            folium.PolyLine(coords, color="blue", weight=2, opacity=0.5).add_to(m)
    else:
        return "<h3>Invalid mode. Choose 'heatmap' or 'dots'.</h3>"
    
    if polygon_coords is not None:
        folium.Polygon(polygon_coords, color="red", weight=2, fill=False).add_to(m)

    return m._repr_html_()


@app.get("/map", response_class=HTMLResponse)
def map_view(
    id: Optional[str] = Query(None, description="User ID or 'all'"),
    coords: Optional[str] = Query(None, description="Polygon coords as 'lat1,lng1;lat2,lng2;lat3,lng3;...'"),
    mode: str = Query("heatmap", description="'heatmap' or 'dots'"),
    connect: bool = Query(False, description="Connect points with a line (dots mode only)"),
):
    """
    Unified map endpoint that handles both ID filtering and polygon filtering.
    
    Usage:
    - Filter by ID: /map?id=123&mode=dots
    - Show all data: /map?id=all&mode=heatmap
    - Filter by polygon: /map?coords=51.1,71.4;51.2,71.5;51.1,71.6&mode=dots
    - If both id and coords are provided, coords takes precedence
    - If neither is provided, defaults to showing all data
    """
    if not CSV_PATH.exists():
        return HTMLResponse("<h3>No CSV file found</h3>")

    use_polygon = coords is not None
    use_id = id is not None and not use_polygon
    
    if not use_polygon and not use_id:
        id = "all"
        use_id = True

    mtime = os.path.getmtime(CSV_PATH)
    df = pd.read_csv(CSV_PATH)

    polygon_coords = None
    
    if use_polygon:
        try:
            polygon_coords = parse_polygon_coords(coords)
            polygon = Polygon(polygon_coords)
            subset = filter_points_in_polygon(df, polygon)
            
            if subset.empty:
                return HTMLResponse("<h3>No data points found within the specified polygon</h3>")
                
            cache_key = ("polygon", coords, mode, connect)
            
        except ValueError as e:
            return HTMLResponse(f"<h3>{str(e)}</h3>")
            
    elif use_id:
        if id == "all":
            subset = df
        else:
            try:
                user_id = int(id)
                subset = df[df["randomized_id"] == user_id]
                if subset.empty:
                    return HTMLResponse(f"<h3>No data found for id={id}</h3>")
            except ValueError:
                return HTMLResponse(f"<h3>Invalid ID format: {id}</h3>")
        
        cache_key = ("id", id, mode, connect)

    cached = _cache.get(cache_key)
    if cached and cached[0] == mtime:
        return cached[1]

    html = generate_map(subset, polygon_coords, mode, connect)
    _cache[cache_key] = (mtime, html)
    return html


@app.get("/ids")
def list_ids():
    """Get list of all available user IDs"""
    if not CSV_PATH.exists():
        return {"error": "CSV file not found"}

    df = pd.read_csv(CSV_PATH)
    ids = df["randomized_id"].unique().tolist()
    return {"ids": ids}