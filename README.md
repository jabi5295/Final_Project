REPORT

This project is mostly analysis. Our project is a website that allows users to figure out the best way from point A to B at Chautauqua park. The website has an interactive map where the user can select their final destination. The map is made up of very precise elevation markers that are color coded, starting at dark blue for low elevation and ranging through the color gradients to dark red at the highest points. The map is overlaid with the real trails at Chautauqua. The code will read your end point selection, and then will analyze the embedded elevation data, downloaded from LiDAR scans, and a trail map to determine the most reasonable route to take. It biases trails, but if there is a much easier route that deviates from the trail, maybe being much more direct or requiring much less elevation gain, the code will direct the route to take the easier path. The code can also operate independently of trails for final destinations that take you far off the beaten path.
Questions/ Answers and Limitations
Q: 	Throughout this project, we asked what scope of implementation was possible for this project. The main question was, could we realistically make the path finding part of the code work for any topographic map. This would mean you could use the software for any place on earth, or even in video games on imagined landscapes. 
A:	The short answer is yes, this is very possible, but the issue is fetching the elevation data in a way the code can use. We found it necessary to manually select and download the portions of a map you wished to use. So in theory, a user could manually input their own LiDAR data and the code could use it, but the program itself cannot fetch it from the internet. 
L:	A limitation outside of our control is that the trail condition status is not provided in our software. Certain trails could be closed, and our code will not explain that before users trek out hoping to hike it. The paths that our code provides could also direct a user through difficult terrain that cannot be pointed out during the analysis.
Provenance
Data was pulled from three places before being installed within our code.
OSMP Trails Map - November 12, 2026
geojson.io | Powered by Mapbox - November 12, 2026
LiDAR - From State of Colorado Office of Information Technology | Boulder County Open Data 2.0 - November 5, 2026

Every choice that would change the paths users see as the easiest route depends on a few things. For starters, the bounds. Our bounds take from 8 1km x 1km squares from the parking lot entrance to South Chautauqua. Others who wish to create other bounds would have to choose different boxes from the LiDAR map data. In addition, they would also need to go to OSMP map trails to export specific hiking trails to overlay on the LiDAR map data. One thing to note when pulling from the OSMP Trails Map is that it will not show trails that are closed with trails that are open, so if someone wants to simulate the full trail region on a specific mountain, they’d have to make sure which ones were closed.

What we cut, and why. There were many things in our original proposal that we ended up cutting. An idea we had was to work with any map. We cut this because we wanted to make sure all our focus was on Chautauqua and making sure that map worked. Another idea was focusing on external factors like traffic throughout the mountain and weather. We ended up cutting it because we thought focusing on just a typical spring day with nice weather would work just fine for our model. 




FILE MAP


File
What Goes In
What Comes Out
Led By
Final Project.py
8 GeoTIFF elevation files, GeoJSON trails / boundary, specified Lon Lat starting coordinate, elevation change math.
Interactive Map of Chautauqua Trails
Jake, Zack, Micah
README.md
Project Report
Report
Jake, Zack, Micah

SPECIFY
Create an interactive elevation mapping and route optimization application for Chautauqua Park in Boulder, Colorado, using Python. Combine 8 GeoTIFF elevation files into one continuous elevation map, measured in feet, and overlay hiking trails from a GeoJSON file. Use a GeoJSON study-area boundary to ensure all elevation data, trails, and routes remain within the defined area. Display elevation using a Turbo color gradient, with clearly labeled elevation values, trails, boundaries, and a fixed starting location at 39°59′59.06″N, 105°16′59.45″W. Allow users to interactively click anywhere within the map to select a destination. Once a destination is selected, calculate the easiest route from the fixed starting location by minimizing terrain steepness and difficult elevation changes rather than simply minimizing distance. The routing algorithm must consider both existing hiking trails and off-trail travel, allowing whichever provides the easiest path. Display the recommended route directly on the elevation map, highlighted in a distinct color, and provide route distance and elevation-change information. Build the application using Python, Rasterio, NumPy, Shapely, Folium, Matplotlib, and Streamlit, with a functional interactive web interface.
Assumption Table
Situation / assumption
our ruling
why
Elevation and 8 GeoTIFF tile grid
Align all 8 sections to a common grid, merge them, and convert elevation values to feet.
Ensures we have a seamless alignment between the different data squares and consistent labels.
Off vs On Trail
We want to model the movement throughout a path by penalizing steep climbs in pairing with existing paths that can allow for off-trail pathing.
This allows us to prioritize the gentlest route while also allowing more adventurous decisions.
User clicks outside the designated 8x2 grid
Rejects the user’s desire to create a destination outside the GeoJSON boundary
This way, routes are restricted inside the grid so we can focus on all info on elevation and trails and keep the software working.
Fixed starting point at 39°59′59.06″N, 105°16′59.45″W 
Snaps a fixed starting point at the beginning of Chautauqua instead of having two points the user chooses.
Helps fix the exact geographic data to a definite point on a trail to help with running everything.

Our spec did change slightly throughout. We did initially consider letting users choose between two different points but we thought it would be better for this initial idea to start with a fixed position. We also didn’t initially want to allow users to go off trail, but added it later.
Like said previously, our core goal was to be able to select any data points within the given limits of Chautauqua Park and find the best/easiest path from one location to another. Our stretch goal was to apply this same code to any topographic map from anywhere else in the world. We did not end up getting to test and apply our stretch goal, but, with the given code, others would be able to download and tweak it to their needs.
Final_Project.py — Jake Binning, Zack Wilkowsky, Micah Friedman
Top Left.tif
Top Right.tif
2nd Left.tif
2nd Right.tif
3rd Left.tif
3rd Right.tif
Bottom Left.tif
Bottom Right.tif
GeoJSON study area.GEOJSON
All of these files shown above were downloaded from different websites whether that was an OSMP Trails map website or LiDAR provided from the county. We used the LiDAR data to download the eight tiff files and a geojson.io website to transfer the trails of Chautauqua to our eight tif files. These would then be arranged all together but we had to pull data from the internet before starting the code.
ANNOTATE
boundary_geojson = mapping(boundary_geo)

This line converts our GEOJSON file into something that will be more readable for the user. It turns a bunch of data points into an actual trail which we gathered from the OSMP trails map. The boundary of the area we are mapping will eventually be added to this code as well so that the trail lines do not exceed our boundary points. 

normalized = Normalize(vmin=low, vmax=high, clip=True)
color_map = matplotlib.colormaps["turbo"]

This line creates our elevation map (color_map) in code by using color grading for certain heights of elevation. The higher elevations labeled as “vmax” will be red-orange and the lower elevations, “vmin” will be a blueish-purple. The elevations will go from red to blue respectively to the height; yellow or green being a middle ground for the median elevation.

folium.PolyLine(
locations=route_coordinates,
color="cyan",
weight=5,
opacity=0.9,
tooltip="Easiest Route"
).add_to(map)

This line of code creates the path that shows the easiest way to a certain point the user selected. The ).add_to(map) function allows this path to be included inside of the interactive map while the other lines will change the appearance of the path.
Verify
Check: At pin-up 1 we had planned to gather the data points of Chautauqua and create an elevation map within the boundaries we had specified.  We did actually achieve this in time using a LiDAR site to get our data, creating our elevation map of Chautauqua within the certain bounds. The graph was quite hard to read as the higher elevations were white or very bright colors that made it almost impossible to determine the change of elevation. This was a key factor because in order for our code to work, we need the elevations to be clearly defined and show a difference between different points. The code returned this which was the code for the different colors in relation to elevations.

AI audit
Prompt: ChatGPT(November 12, 2026)
Can you help me generate some changes and new additions to a current code that demonstrates the elevation of Chautauqua Park in Boulder, Colorado. This code is bounded by eight tif files that are over most of the park and have data points for each  square kilometer. We also currently have a trail map that is in a GEOJSON code format. Is there any way to combine both the elevation and trail map to overlap them while still keeping the boundaries? If possible, make this interactive and let the user choose where they would like to travel to on the map. A key note is that we will have a set starting point at coordinates (39.999739, -105.283181) which will be at the top right of the park where the different trailheads meet. The certain path that is output by the code should be the easiest for the user(lowest slope of elevation). Also, make the elevation and distances measured in American standard instead of metric since our location resides within the US and would be more appropriate for the people looking at this plot.

Output Code:


This is the output of some of the code that was output from ChatGPT after our prompt. Some key changes were moving all of our 8 tif files into one folder for better organization which proved to be very helpful in this case. This code also automatically input the specific colors that were used for the elevation map as well as the trails. Later in our process, we changed the color of the trails to be white so it was easier to read for the person using the code. This also led us to change the colors of the heat map as the trails were hardly visible at higher elevation points. Overall, it was super helpful to have the LLM create a code that had the elevation map and trails overlap so we could easily understand where we would go and what trails would be the best in order to get to a certain location. 








Inputs:
OSMP Trails Map 
geojson.io | Powered by Mapbox 
LiDAR - From State of Colorado Office of Information Technology | Boulder County Open Data 2.0 
I used the LiDAR data to create certain boundary points for Chautauqua Park which were then used to locate the specific trails in the OSMP Trails Map. An important specification is that the current trails in our code were only the ones open on November 19, 2026. If some new trails open, a new trail map boundary will have to be created which will then be plugged into the GEOJSON website for the trail code overlapping the elevation map. 

Website:
Chautauqua Park Route Finder 


