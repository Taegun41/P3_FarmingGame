"""OBJ (+ one Kd colour per material) -> GLB with flat colours, no textures. usage: obj2glb.py in.obj out.glb"""
import json, struct, sys, os
import numpy as np
src, dst = sys.argv[1], sys.argv[2]
kd, cur = {}, None
for l in open(os.path.join(os.path.dirname(src), 'materials.mtl')):
    t = l.split()
    if t[:1] == ['newmtl']: cur = t[1]
    elif t[:1] == ['Kd']: kd[cur] = [float(x) for x in t[1:4]]
V, N, groups, mat = [], [], {}, None
for l in open(src):
    t = l.split()
    if not t: continue
    if t[0] == 'v': V.append([float(x) for x in t[1:4]])
    elif t[0] == 'vn': N.append([float(x) for x in t[1:4]])
    elif t[0] == 'usemtl': mat = t[1]
    elif t[0] == 'f':
        c = [(int(a.split('/')[0]) - 1, int(a.split('/')[2]) - 1 if a.count('/') == 2 and a.split('/')[2] else -1) for a in t[1:]]
        groups.setdefault(mat or next(iter(kd)), []).append(c)
V, N = np.array(V, np.float32), np.array(N, np.float32)
bin_, views, accs, prims, mats = b'', [], [], [], []
def add(arr, target, comp, typ):
    global bin_
    off = len(bin_); data = arr.tobytes(); bin_ += data + b'\0' * (-len(data) % 4)
    views.append({"buffer": 0, "byteOffset": off, "byteLength": len(data), "target": target})
    a = {"bufferView": len(views) - 1, "componentType": comp, "count": len(arr), "type": typ}
    if typ == "VEC3": a["min"], a["max"] = arr.min(0).tolist(), arr.max(0).tolist()
    accs.append(a); return len(accs) - 1
for m, faces in groups.items():
    P, Nn, I = [], [], []
    for f in faces:
        pts = V[[i for i, _ in f]]
        fn = np.cross(pts[1] - pts[0], pts[2] - pts[0]); fn /= (np.linalg.norm(fn) or 1)
        k = len(P)
        for vi, ni in f:
            P.append(V[vi]); Nn.append(N[ni] if ni >= 0 else fn)
        for j in range(1, len(f) - 1): I += [k, k + j, k + j + 1]
    pa = add(np.array(P, np.float32), 34962, 5126, "VEC3"); na = add(np.array(Nn, np.float32), 34962, 5126, "VEC3")
    ia = add(np.array(I, np.uint32), 34963, 5125, "SCALAR")
    mats.append({"name": m, "pbrMetallicRoughness": {"baseColorFactor": kd.get(m, [0.8] * 3) + [1.0], "metallicFactor": 0.0, "roughnessFactor": 0.9}})
    prims.append({"attributes": {"POSITION": pa, "NORMAL": na}, "indices": ia, "material": len(mats) - 1})
name = os.path.splitext(os.path.basename(dst))[0]
js = {"asset": {"version": "2.0", "generator": "obj2glb (P3)"}, "scene": 0, "scenes": [{"nodes": [0]}],
      "nodes": [{"name": name, "mesh": 0}], "meshes": [{"name": name, "primitives": prims}], "materials": mats,
      "accessors": accs, "bufferViews": views, "buffers": [{"byteLength": len(bin_)}]}
j = json.dumps(js).encode(); j += b' ' * (-len(j) % 4)
out = struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(j) + 8 + len(bin_)) + struct.pack('<II', len(j), 0x4E4F534A) + j + struct.pack('<II', len(bin_), 0x004E4942) + bin_
open(dst, 'wb').write(out); print('wrote', dst, len(out), 'bytes', {m: len(f) for m, f in groups.items()})
