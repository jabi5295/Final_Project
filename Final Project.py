# ================================================================
# CHAUTAUQUA PARK ELEVATION + TRAILS + EASIEST-ROUTE FINDER
#
# Run this in VS Code with:
#   streamlit run chautauqua_app.py
#
# Put this Python file in the SAME folder as the 8 .tif files and
# the GeoJSON file. See the setup instructions in the ChatGPT reply.
# ================================================================

from pathlib import Path
import heapq
import json
import math

import numpy as np
import rasterio
from rasterio.merge import merge
from rasterio.features import rasterize
from rasterio.transform import Affine
from shapely.geometry import shape, mapping, Point, LineString, MultiLineString
from shapely.ops import transform as shapely_transform
from pyproj import Transformer
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize
import matplotlib
from matplotlib import cm
import folium
from folium.raster_layers import ImageOverlay
from streamlit_folium import st_folium
import streamlit as st


# ================================================================
# 1. FILE LOCATIONS
# ================================================================

# This uses the folder where this .py file is saved.
DATA_FOLDER = Path(__file__).resolve().parent

ELEVATION_FILES = [
    DATA_FOLDER / "Top Left.tif",
    DATA_FOLDER / "Top Right.tif",
    DATA_FOLDER / "2nd Left.tif",
    DATA_FOLDER / "2nd Right.tif",
    DATA_FOLDER / "3rd Left.tif",
    DATA_FOLDER / "3rd Right.tif",
    DATA_FOLDER / "Bottom Left.tif",
    DATA_FOLDER / "Bottom Right.tif",
]

GEOJSON_FILE = DATA_FOLDER / "GeoJSON study area.geojson"


# ================================================================
# 2. PROJECT SETTINGS
# ================================================================

# Fixed gathering/start point near the upper-right end of the trail.
# This is 39°59'59.06"N, 105°16'59.45"W.
START_LAT = 39.9997389
START_LON = -105.2831806

# Route grid cells are approximately 10 meters wide.
# If routing is slow, change this to 15 or 20.
ROUTE_CELL_SIZE_M = 10.0

# Higher values make the route avoid steep slopes more strongly.
SLOPE_PENALTY = 12.0

# Existing trails are preferred, but the route is allowed to leave them.
# A value of 0.80 means a trail cell costs 20% less than an equivalent
# off-trail cell before slope is considered.
TRAIL_COST_MULTIPLIER = 0.80

# Elevation source is meters; display elevations in feet.
METERS_TO_FEET = 3.28084

# The horizontal part of the raster CRS is NAD83(2011) / UTM zone 13N.
MAP_CRS = "EPSG:6342"


# ================================================================
# 3. LOAD AND PREPARE THE ELEVATION + TRAIL DATA
# ================================================================

@st.cache_data(show_spinner="Loading elevation tiles and trail data...")
def load_map_data():
    # Check that all expected files exist.
    missing = [str(p.name) for p in ELEVATION_FILES + [GEOJSON_FILE] if not p.exists()]
    if missing:
        raise FileNotFoundError(
            "These files are missing from the same folder as chautauqua_app.py:\n"
            + "\n".join(missing)
        )

    # Merge the 8 adjacent GeoTIFF elevation tiles.
    raster_sources = [rasterio.open(path) for path in ELEVATION_FILES]
    try:
        mosaic, mosaic_transform = merge(
            raster_sources,
            nodata=np.nan,
            method="first"
        )
        raster_crs = raster_sources[0].crs
        raster_nodata = raster_sources[0].nodata
    finally:
        for source in raster_sources:
            source.close()

    elevation_full = mosaic[0].astype("float32")

    # Read the trail GeoJSON.
    with open(GEOJSON_FILE, "r", encoding="utf-8") as file:
        trail_geojson = json.load(file)

    # Convert coordinates between longitude/latitude and the raster's
    # horizontal coordinate system (UTM Zone 13N).
    to_utm = Transformer.from_crs("EPSG:4326", MAP_CRS, always_xy=True)
    from_utm = Transformer.from_crs(MAP_CRS, "EPSG:4326", always_xy=True)

    boundary_geo = None
    trail_features_utm = []

    for feature in trail_geojson.get("features", []):
        geometry_data = feature.get("geometry")
        if not geometry_data:
            continue

        geometry = shape(geometry_data)
        properties = feature.get("properties", {})

        if properties.get("Name") == "Study Area Boundary":
            boundary_geo = geometry
        elif geometry.geom_type in ("LineString", "MultiLineString"):
            trail_utm = shapely_transform(
                lambda x, y, z=None: to_utm.transform(x, y),
                geometry
            )
            trail_features_utm.append((properties, trail_utm))

    if boundary_geo is None:
        raise ValueError(
            'The GeoJSON must contain a polygon with property Name = '
            '"Study Area Boundary".'
        )

    boundary_utm = shapely_transform(
        lambda x, y, z=None: to_utm.transform(x, y),
        boundary_geo
    )

    # The supplied elevation tiles have 0.5 m cells. Average groups of
    # pixels into larger cells for a faster route search.
    cell_size = ROUTE_CELL_SIZE_M
    source_pixel_size = abs(mosaic_transform.a)

    if abs(source_pixel_size - abs(mosaic_transform.e)) > 0.001:
        raise ValueError("The elevation pixels are not square; update the resampling.")

    factor = max(1, int(round(cell_size / source_pixel_size)))
    rows = (elevation_full.shape[0] // factor) * factor
    cols = (elevation_full.shape[1] // factor) * factor
    cropped = elevation_full[:rows, :cols]

    # Average elevation values within each route cell.
    elevation_grid = cropped.reshape(
        rows // factor, factor, cols // factor, factor
    ).mean(axis=(1, 3)).astype("float32")

    grid_transform = Affine(
        mosaic_transform.a * factor,
        0,
        mosaic_transform.c,
        0,
        mosaic_transform.e * factor,
        mosaic_transform.f
    )

    grid_rows, grid_cols = elevation_grid.shape

    # Make a mask for cells inside the study boundary.
    boundary_mask = rasterize(
        [(mapping(boundary_utm), 1)],
        out_shape=(grid_rows, grid_cols),
        transform=grid_transform,
        fill=0,
        dtype="uint8",
        all_touched=False
    ).astype(bool)

    # Mask invalid elevation values and cells outside the boundary.
    valid_mask = (
        np.isfinite(elevation_grid)
        & (elevation_grid > -1000)
        & boundary_mask
    )

    # Convert each trail line to a thin corridor in the route grid.
    # Buffering by half a cell helps trails line up with the grid.
    trail_shapes = []
    for _, trail_line in trail_features_utm:
        clipped = trail_line.intersection(boundary_utm)
        if not clipped.is_empty:
            trail_shapes.append((mapping(clipped.buffer(cell_size * 0.55)), 1))

    if trail_shapes:
        trail_mask = rasterize(
            trail_shapes,
            out_shape=(grid_rows, grid_cols),
            transform=grid_transform,
            fill=0,
            dtype="uint8",
            all_touched=True
        ).astype(bool)
    else:
        trail_mask = np.zeros((grid_rows, grid_cols), dtype=bool)

    # Keep the original trail linework for drawing on the map.
    trails_geojson_features = []
    for properties, trail_line in trail_features_utm:
        clipped = trail_line.intersection(boundary_utm)
        if clipped.is_empty:
            continue

        clipped_geo = shapely_transform(
            lambda x, y, z=None: from_utm.transform(x, y),
            clipped
        )
        if clipped_geo.geom_type in ("LineString", "MultiLineString"):
            trails_geojson_features.append({
                "type": "Feature",
                "properties": {
                    "trail_name": properties.get("TRAILNAME", "Trail"),
                    "difficulty": properties.get("DIFFICULTY", ""),
                    "trail_type": properties.get("TRAILTYPE", "")
                },
                "geometry": mapping(clipped_geo)
            })

    boundary_geojson = mapping(boundary_geo)

    # Geographic bounds for the elevation image overlay.
    left = grid_transform.c
    top = grid_transform.f
    right = left + grid_transform.a * grid_cols
    bottom = top + grid_transform.e * grid_rows

    southwest = from_utm.transform(left, bottom)
    northeast = from_utm.transform(right, top)
    image_bounds = [
        [southwest[1], southwest[0]],
        [northeast[1], northeast[0]]
    ]

    return (
        elevation_grid,
        valid_mask,
        trail_mask,
        grid_transform,
        boundary_geojson,
        trails_geojson_features,
        image_bounds,
        from_utm,
        to_utm
    )


# ================================================================
# 4. CONVERT MAP COORDINATES TO ROUTE-GRID CELLS
# ================================================================

def coordinate_to_cell(latitude, longitude, transform, rows, cols, to_utm):
    x, y = to_utm.transform(longitude, latitude)

    col = int((x - transform.c) / transform.a)
    row = int((y - transform.f) / transform.e)

    if row < 0 or row >= rows or col < 0 or col >= cols:
        return None

    return row, col


def cell_to_coordinate(row, col, transform, from_utm):
    x = transform.c + (col + 0.5) * transform.a
    y = transform.f + (row + 0.5) * transform.e
    longitude, latitude = from_utm.transform(x, y)
    return latitude, longitude


# ================================================================
# 5. A* ROUTE FINDER
# ================================================================

def find_easiest_route(
    elevation,
    valid_mask,
    trail_mask,
    start_cell,
    goal_cell,
    cell_size
):
    """
    Find a route with a cost based on:
      1. Horizontal distance.
      2. Elevation slope between neighboring cells.
      3. A preference for existing trails.

    Off-trail cells remain available, so the route can leave a trail
    when doing so creates a gentler route.
    """

    rows, cols = elevation.shape

    if not valid_mask[start_cell]:
        raise ValueError("The fixed starting point is outside the valid map area.")
    if not valid_mask[goal_cell]:
        raise ValueError("Choose a destination inside the study-area boundary.")

    # 8 directions: up, down, left, right, and four diagonals.
    directions = [
        (-1, 0), (1, 0), (0, -1), (0, 1),
        (-1, -1), (-1, 1), (1, -1), (1, 1)
    ]

    open_heap = []
    heapq.heappush(open_heap, (0.0, start_cell))

    came_from = {}
    g_score = {start_cell: 0.0}
    closed = set()

    # The minimum possible multiplier is the trail multiplier.
    # This keeps the heuristic admissible.
    minimum_multiplier = min(1.0, TRAIL_COST_MULTIPLIER)

    def heuristic(cell):
        dr = goal_cell[0] - cell[0]
        dc = goal_cell[1] - cell[1]
        return math.hypot(dr, dc) * cell_size * minimum_multiplier

    while open_heap:
        _, current = heapq.heappop(open_heap)

        if current in closed:
            continue

        if current == goal_cell:
            # Reconstruct route from destination back to start.
            route = [current]
            while current in came_from:
                current = came_from[current]
                route.append(current)
            route.reverse()
            return route, g_score[goal_cell]

        closed.add(current)
        current_row, current_col = current

        for dr, dc in directions:
            next_row = current_row + dr
            next_col = current_col + dc

            if not (0 <= next_row < rows and 0 <= next_col < cols):
                continue
            if not valid_mask[next_row, next_col]:
                continue

            neighbor = (next_row, next_col)
            if neighbor in closed:
                continue

            horizontal_distance = cell_size * math.hypot(dr, dc)

            elevation_change = abs(
                float(elevation[next_row, next_col])
                - float(elevation[current_row, current_col])
            )

            slope = elevation_change / horizontal_distance

            # A slope of zero costs about the horizontal distance.
            # Steeper connections cost more.
            slope_factor = 1.0 + SLOPE_PENALTY * slope

            # Prefer existing trails without forcing the route to use them.
            if trail_mask[next_row, next_col]:
                surface_factor = TRAIL_COST_MULTIPLIER
            else:
                surface_factor = 1.0

            step_cost = (
                horizontal_distance
                * slope_factor
                * surface_factor
            )

            tentative_score = g_score[current] + step_cost

            if tentative_score < g_score.get(neighbor, float("inf")):
                came_from[neighbor] = current
                g_score[neighbor] = tentative_score
                estimated_total = tentative_score + heuristic(neighbor)
                heapq.heappush(open_heap, (estimated_total, neighbor))

    return None, None


# ================================================================
# 6. CREATE THE ELEVATION IMAGE
# ================================================================

def make_elevation_overlay(elevation, valid_mask):
    # Convert meters to feet for display.
    elevation_feet = elevation * METERS_TO_FEET

    values = elevation_feet[valid_mask]
    low = float(np.nanpercentile(values, 2))
    high = float(np.nanpercentile(values, 98))

    normalized = Normalize(vmin=low, vmax=high, clip=True)
    color_map = matplotlib.colormaps["turbo"]

    rgba = color_map(normalized(elevation_feet))
    rgba[..., 3] = np.where(valid_mask, 0.78, 0.0)

    # Return the RGBA image array directly to Folium.
    return rgba, low, high
    from io import BytesIO
    from PIL import Image

    image = Image.fromarray((rgba * 255).astype("uint8"), mode="RGBA")
    image_buffer = BytesIO()
    image.save(image_buffer, format="PNG")
    image_buffer.seek(0)

    return image_buffer, low, high


# ================================================================
# 7. BUILD THE INTERACTIVE MAP
# ================================================================

st.set_page_config(
    page_title="Chautauqua Park Route Finder",
    page_icon="🥾",
    layout="wide"
)

st.title("Chautauqua Park Elevation & Trail Route Finder")
st.write(
    "The elevation map and hiking trails are layered together. "
    "The green marker is the fixed starting point near the upper-right "
    "end of the trail. Click anywhere inside the study boundary to choose "
    "a destination, then calculate the easiest route."
)

try:
    (
        elevation,
        valid_mask,
        trail_mask,
        grid_transform,
        boundary_geojson,
        trails_geojson_features,
        image_bounds,
        from_utm,
        to_utm
    ) = load_map_data()

except Exception as error:
    st.error(str(error))
    st.stop()


# Fixed start point converted to a grid cell.
grid_rows, grid_cols = elevation.shape
start_cell = coordinate_to_cell(
    START_LAT,
    START_LON,
    grid_transform,
    grid_rows,
    grid_cols,
    to_utm
)

if start_cell is None or not valid_mask[start_cell]:
    st.error(
        "The saved starting coordinate is not inside the valid elevation map. "
        "Check START_LAT and START_LON near the top of the code."
    )
    st.stop()


# Store the clicked destination between Streamlit reruns.
if "destination" not in st.session_state:
    st.session_state.destination = None

if "route_cells" not in st.session_state:
    st.session_state.route_cells = None

if "route_cost" not in st.session_state:
    st.session_state.route_cost = None


# Make the elevation image.
overlay_image, elevation_low, elevation_high = make_elevation_overlay(
    elevation,
    valid_mask
)

# Center the map on the study area.
center_lat = (image_bounds[0][0] + image_bounds[1][0]) / 2
center_lon = (image_bounds[0][1] + image_bounds[1][1]) / 2

map_object = folium.Map(
    location=[center_lat, center_lon],
    zoom_start=15,
    tiles="OpenStreetMap",
    control_scale=True
)

# Elevation layer.
ImageOverlay(
    image=overlay_image,
    bounds=image_bounds,
    opacity=0.82,
    name="Elevation (feet)",
    interactive=False,
    cross_origin=False,
    zindex=1
).add_to(map_object)

# Study-area boundary.
folium.GeoJson(
    boundary_geojson,
    name="Study Area Boundary",
    style_function=lambda feature: {
        "color": "black",
        "weight": 2,
        "fill": False
    }
).add_to(map_object)

# Trail lines. A dark outline plus a light center makes them visible
# over both bright and dark elevation colors.
trail_collection = {
    "type": "FeatureCollection",
    "features": trails_geojson_features
}

folium.GeoJson(
    trail_collection,
    name="Trails",
    style_function=lambda feature: {
        "color": "#242424",
        "weight": 4,
        "opacity": 0.95
    },
    tooltip=folium.GeoJsonTooltip(
        fields=["trail_name", "difficulty"],
        aliases=["Trail:", "Difficulty:"],
        localize=True
    )
).add_to(map_object)

folium.GeoJson(
    trail_collection,
    name="Trail highlight",
    style_function=lambda feature: {
        "color": "#ffffff",
        "weight": 1.8,
        "opacity": 1.0
    }
).add_to(map_object)

# Fixed starting marker.
folium.Marker(
    [START_LAT, START_LON],
    tooltip="Fixed starting point",
    popup="START — upper-right trailhead",
    icon=folium.Icon(color="green", icon="flag")
).add_to(map_object)

# Show the selected destination, if one has been clicked.
if st.session_state.destination is not None:
    destination_lat, destination_lon = st.session_state.destination
    folium.Marker(
        [destination_lat, destination_lon],
        tooltip="Selected destination",
        popup="DESTINATION",
        icon=folium.Icon(color="red", icon="map-marker")
    ).add_to(map_object)

# Show the calculated route, if one exists.
if st.session_state.route_cells:
    route_latlon = [
        cell_to_coordinate(r, c, grid_transform, from_utm)
        for r, c in st.session_state.route_cells
    ]

    folium.PolyLine(
        route_latlon,
        color="#00e5ff",
        weight=6,
        opacity=0.95,
        tooltip="Recommended easiest route"
    ).add_to(map_object)

# Layer selector and map legend.
folium.LayerControl(collapsed=False).add_to(map_object)

legend_html = f"""
<div style="
 position: fixed;
 bottom: 28px; left: 18px; z-index: 9999;
 background: white; padding: 9px 12px; border: 1px solid #555;
 border-radius: 5px; font-size: 12px; line-height: 1.5;">
 <b>Elevation (feet)</b><br>
 <span style="color:#313695;">■</span> Lower:
 {elevation_low:,.0f} ft<br>
 <span style="color:#a50026;">■</span> Higher:
 {elevation_high:,.0f} ft<br>
 <span style="color:green;">●</span> Starting point<br>
 <span style="color:red;">●</span> Selected destination<br>
 <span style="color:#00a9c7;">━</span> Recommended route
</div>
"""
map_object.get_root().html.add_child(folium.Element(legend_html))

st.subheader("Interactive map")
st.caption(
    "Click the map once to select a destination. Choose a point inside "
    "the black study-area boundary."
)

map_result = st_folium(
    map_object,
    width=None,
    height=700,
    returned_objects=["last_clicked"],
    key="chautauqua_map"
)

# Capture a new map click.
if map_result and map_result.get("last_clicked"):
    clicked = map_result["last_clicked"]
    clicked_coordinate = (clicked["lat"], clicked["lng"])

    if clicked_coordinate != st.session_state.destination:
        st.session_state.destination = clicked_coordinate
        st.session_state.route_cells = None
        st.session_state.route_cost = None


# ================================================================
# 8. DESTINATION AND ROUTE CONTROLS
# ================================================================

left_col, right_col = st.columns([1, 1])

with left_col:
    if st.session_state.destination is None:
        st.info("No destination selected yet. Click a point on the map.")
    else:
        dest_lat, dest_lon = st.session_state.destination
        st.success(
            f"Destination selected: {dest_lat:.6f}, {dest_lon:.6f}"
        )

with right_col:
    calculate_button = st.button(
        "Find easiest route",
        type="primary",
        use_container_width=True,
        disabled=(st.session_state.destination is None)
    )

if calculate_button:
    destination_lat, destination_lon = st.session_state.destination

    goal_cell = coordinate_to_cell(
        destination_lat,
        destination_lon,
        grid_transform,
        grid_rows,
        grid_cols,
        to_utm
    )

    if goal_cell is None or not valid_mask[goal_cell]:
        st.error(
            "That point is outside the valid study area. "
            "Click inside the black boundary and try again."
        )
    else:
        with st.spinner("Finding the route with the lowest slope cost..."):
            route, route_cost = find_easiest_route(
                elevation,
                valid_mask,
                trail_mask,
                start_cell,
                goal_cell,
                ROUTE_CELL_SIZE_M
            )

        if route is None:
            st.error("No route could be found between those points.")
        else:
            st.session_state.route_cells = route
            st.session_state.route_cost = route_cost
            st.rerun()


# Display route information.
if st.session_state.route_cells:
    route = st.session_state.route_cells

    # Approximate route distance from the grid steps.
    route_distance_m = 0.0
    for index in range(1, len(route)):
        r1, c1 = route[index - 1]
        r2, c2 = route[index]
        route_distance_m += ROUTE_CELL_SIZE_M * math.hypot(r2-r1, c2-c1)

    start_elevation_ft = float(elevation[start_cell]) * METERS_TO_FEET
    end_elevation_ft = float(elevation[route[-1]]) * METERS_TO_FEET
    elevation_change_ft = end_elevation_ft - start_elevation_ft

    st.subheader("Recommended route")
    metric1, metric2, metric3 = st.columns(3)
    metric1.metric("Approximate distance", f"{route_distance_m:.0f} m")
    metric2.metric("Starting elevation", f"{start_elevation_ft:,.0f} ft")
    metric3.metric("Destination elevation", f"{end_elevation_ft:,.0f} ft")

    st.write(
        f"Net elevation change: **{elevation_change_ft:+,.0f} ft**. "
        "The cyan line is the route with the lowest calculated combination "
        "of distance and slope cost, while giving a preference to existing trails."
    )

    st.warning(
        "This is a terrain-based planning estimate, not an official trail "
        "recommendation. The model does not check closures, cliffs, vegetation, "
        "private property, surface conditions, or real-world obstacles. "
        "Verify the route on the ground and stay on permitted routes."
    )

st.divider()
st.caption(
    "Route method: A* search on a roughly 10 m elevation grid. "
    "Steeper cell-to-cell changes increase route cost; mapped trails receive "
    "a modest preference, but off-trail cells are still considered."
)
