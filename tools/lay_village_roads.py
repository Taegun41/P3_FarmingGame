"""P3: replace the village's Kenney road tiles (scene.json) with Quaternius Downtown City street pieces.

Grid of the starter village: roads along x at z = +-16 (x -60..60) and along z at x = +-24 (z -52..52),
four crossings at (+-24, +-16), crosswalks at (0, +-16) and (+-24, 0).
Pieces are scaled by K = 0.75 so a street with its two sidewalks is 9 m wide (Kenney roads were 8 m).
The crossing piece is 18 m square (its crosswalk stripes reach 3.3 m further, onto the streets), so the
straight pieces start right at its edge. Between two crossings they are stretched a little along the road
("stretch") so a whole number of pieces fills the gap exactly: no overlap, no gap.
Run once from the project folder: python tools/lay_village_roads.py
"""
import json
import math

K = 0.75
STRAIGHT = 6.0 * K              # Street_2Lane: 6 m long (x), 12 m wide with sidewalks (z)
CROSS_HALF = 9.0 * K            # Street_4WayIntersection: 18 m square (+ crosswalk decals reaching 12.33)
Y_STRAIGHT, Y_CROSS, Y_DECAL = 0.11, 0.12, 0.13   # asphalt is 0.15 m below the sidewalks; crossings drawn on top
DIR = "quaternius-city/"
OLD = ("city-kit-roads/road-straight.glb", "city-kit-roads/road-crossroad-path.glb", "city-kit-roads/road-crossing.glb")


def piece(model, x, z, rot, y, stretch=1.0):
    p = {"model": DIR + model, "pos": [round(x, 3), y, round(z, 3)], "rotY": rot, "scale": K}
    if abs(stretch - 1.0) > 1e-6:
        p["stretch"] = round(stretch, 4)
    return p


def fill(a, b, outward_from=None):
    """[(centre, stretch)] of straight pieces covering [a, b]. Next to one crossing the first seam sits on the
    crossing's edge and the last piece may run past the map edge; between two crossings n pieces are
    stretched to fill the gap exactly."""
    if outward_from in ("a", "b"):
        n = math.ceil((b - a) / STRAIGHT - 1e-6)
        if outward_from == "a":
            return [(a + STRAIGHT * (k + 0.5), 1.0) for k in range(n)]
        return [(b - STRAIGHT * (k + 0.5), 1.0) for k in range(n)]
    n = max(1, round((b - a) / STRAIGHT))
    step = (b - a) / n
    return [(a + step * (k + 0.5), step / STRAIGHT) for k in range(n)]


def roads():
    out = []
    for zc in (-16, 16):                       # along x
        for a, b, side in ((-60, -24 - CROSS_HALF, "b"), (-24 + CROSS_HALF, 24 - CROSS_HALF, None),
                           (24 + CROSS_HALF, 60, "a")):
            out += [piece("Street_2Lane.gltf", x, zc, 0, Y_STRAIGHT, st) for x, st in fill(a, b, side)]
    for xc in (-24, 24):                       # along z
        for a, b, side in ((-52, -16 - CROSS_HALF, "b"), (-16 + CROSS_HALF, 16 - CROSS_HALF, None),
                           (16 + CROSS_HALF, 52, "a")):
            out += [piece("Street_2Lane.gltf", xc, z, 90, Y_STRAIGHT, st) for z, st in fill(a, b, side)]
    out += [piece("Street_4WayIntersection.gltf", x, z, 0, Y_CROSS) for x in (-24, 24) for z in (-16, 16)]
    out += [piece("Decal_Crosswalk.gltf", 0, z, 0, Y_DECAL) for z in (-16, 16)]
    out += [piece("Decal_Crosswalk.gltf", x, 0, 90, Y_DECAL) for x in (-24, 24)]
    return out


if __name__ == "__main__":
    with open("scene.json", encoding="utf-8") as f:
        d = json.load(f)
    keep = [p for p in d["props"] if p["model"] not in OLD and not p["model"].startswith(DIR)]
    new = roads()
    d["props"] = new + keep
    with open("scene.json", "w", encoding="utf-8") as f:
        f.write(json.dumps(d, indent=1))
    print(f"placed {len(new)} street pieces, kept {len(keep)} other props")
