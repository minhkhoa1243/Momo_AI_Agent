"""Build the Studio's original glTF mannequin and fitted garment templates."""

import json
import math
import struct
from pathlib import Path

SEGMENTS = 28
buffer = bytearray()
views, accessors, meshes, nodes = [], [], [], []


def accessor(rows, code, component, shape, target):
    if shape == "SCALAR":
        rows = [(value,) for row in rows for value in row]
    offset = len(buffer)
    count = len(rows[0])
    buffer.extend(struct.pack(f"<{len(rows) * count}{code}", *(value for row in rows for value in row)))
    views.append(
        {
            "buffer": 0,
            "byteOffset": offset,
            "byteLength": len(buffer) - offset,
            "target": target,
        }
    )
    buffer.extend(b"\0" * (-len(buffer) % 4))
    accessors.append(
        {
            "bufferView": len(views) - 1,
            "componentType": component,
            "count": len(rows),
            "type": shape,
            "min": [min(row[column] for row in rows) for column in range(count)],
            "max": [max(row[column] for row in rows) for column in range(count)],
        }
    )
    return len(accessors) - 1


def smooth(profile):
    """Interpolate adjacent ellipse rings with Catmull-Rom splines."""
    for i in range(len(profile) - 1):
        before, first, second, after = (
            profile[max(0, i - 1)],
            profile[i],
            profile[i + 1],
            profile[min(i + 2, len(profile) - 1)],
        )
        for step in range(4):
            t = step / 4
            yield tuple(
                0.5 * ((2 * a) + (-p + b) * t + (2 * p - 5 * a + 4 * b - q) * t**2 + (-p + 3 * a - 3 * b + q) * t**3)
                for p, a, b, q in zip(before, first, second, after, strict=True)
            )
    yield profile[-1]


def tube(profile, mirror=1):
    # Rows are height, left/right center, front/back center, half-width and half-depth.
    rings = list(smooth(profile))
    positions, normals, faces = [], [], []
    for i, (y, x, z, rx, rz) in enumerate(rings):
        low, high = rings[max(0, i - 1)], rings[min(len(rings) - 1, i + 1)]
        dy, dx, dz, drx, drz = (b - a for a, b in zip(low, high, strict=True))
        for j in range(SEGMENTS):
            theta = j * math.tau / SEGMENTS
            u, v = math.cos(theta), math.sin(theta)
            tx, tz = -rx * v, rz * u
            normal = (dy * tz, (dz + drz * v) * tx - (dx + drx * u) * tz, -dy * tx)
            length = math.sqrt(sum(value * value for value in normal)) or 1
            positions.append((mirror * (x + rx * u), y, z + rz * v))
            normals.append((mirror * normal[0] / length, normal[1] / length, normal[2] / length))
            if i == len(rings) - 1:
                continue
            a, b = i * SEGMENTS + j, i * SEGMENTS + (j + 1) % SEGMENTS
            for triangle in ((a, a + SEGMENTS, b), (b, a + SEGMENTS, b + SEGMENTS)):
                faces.append((triangle if mirror == 1 else triangle[::-1], j < SEGMENTS // 2))
    return positions, normals, faces


def pair(profile):
    return [tube(profile), tube(profile, -1)]


def add_model(name, parts, dressed=False, shoe=False):
    position, normal, front, back = [], [], [], []
    for points, directions, faces in parts:
        for triangle, is_front in faces:
            (front if is_front else back).append(tuple(len(position) + i for i in triangle))
        position.extend(points)
        normal.extend(directions)
    attrs = {
        "POSITION": accessor(position, "f", 5126, "VEC3", 34962),
        "NORMAL": accessor(normal, "f", 5126, "VEC3", 34962),
    }
    if not dressed:
        primitives = [
            {
                "attributes": attrs,
                "indices": accessor(front + back, "H", 5123, "SCALAR", 34963),
                "material": 0,
            }
        ]
    else:
        flat = [(z if shoe else x, y) for x, y, z in position]
        left, right = min(x for x, _ in flat), max(x for x, _ in flat)
        low, high = min(y for _, y in flat), max(y for _, y in flat)
        primitives = []
        for slot, faces in enumerate((front, back)):
            uv = [((x - left) / (right - left), (high - y) / (high - low)) for x, y in flat]
            if slot == 1:
                uv = [(1 - u if not shoe else u, v) for u, v in uv]
            primitives.append(
                {
                    "attributes": {
                        **attrs,
                        "TEXCOORD_0": accessor(uv, "f", 5126, "VEC2", 34962),
                    },
                    "indices": accessor(faces, "H", 5123, "SCALAR", 34963),
                    "material": slot + 1,
                }
            )
    nodes.append({"name": name, "mesh": len(meshes)})
    meshes.append({"primitives": primitives})


def vertical(profile, x=0):
    return [(y, x, z, width, depth) for y, z, width, depth in profile]


torso = vertical(
    [
        (0.79, 0.0, 0.07, 0.055),
        (0.88, 0, 0.143, 0.10),
        (1.01, 0.005, 0.145, 0.102),
        (1.13, 0.012, 0.125, 0.084),
        (1.29, 0.025, 0.17, 0.104),
        (1.40, 0.015, 0.187, 0.096),
        (1.48, 0, 0.17, 0.072),
        (1.52, 0, 0.067, 0.055),
    ]
)
head = vertical(
    [
        (1.485, 0, 0.039, 0.046),
        (1.56, 0, 0.041, 0.043),
        (1.60, 0.008, 0.065, 0.065),
        (1.68, 0.013, 0.079, 0.076),
        (1.77, 0.008, 0.072, 0.069),
        (1.825, 0, 0.034, 0.037),
        (1.836, 0, 0.003, 0.003),
    ]
)
arm = [
    (0.89, 0.305, 0.035, 0.012, 0.012),
    (0.935, 0.316, 0.034, 0.03, 0.023),
    (0.985, 0.309, 0.016, 0.025, 0.023),
    (1.08, 0.287, 0.009, 0.04, 0.036),
    (1.19, 0.263, 0.003, 0.042, 0.038),
    (1.31, 0.228, -0.001, 0.049, 0.049),
    (1.425, 0.190, 0, 0.064, 0.053),
    (1.484, 0.171, 0, 0.026, 0.032),
]
leg = [
    (0.048, 0.081, 0.063, 0.045, 0.073),
    (0.104, 0.080, 0.025, 0.039, 0.040),
    (0.18, 0.077, 0.012, 0.037, 0.036),
    (0.31, 0.076, 0.004, 0.050, 0.048),
    (0.48, 0.078, 0.012, 0.046, 0.044),
    (0.62, 0.081, 0.013, 0.056, 0.058),
    (0.78, 0.078, 0.010, 0.068, 0.077),
    (0.94, 0.074, 0, 0.074, 0.085),
]
add_model("Mannequin", [tube(torso), tube(head), *pair(arm), *pair(leg)])

jacket = vertical(
    [
        (1.013, 0.007, 0.164, 0.11),
        (1.087, 0.012, 0.155, 0.107),
        (1.24, 0.024, 0.176, 0.12),
        (1.39, 0.014, 0.204, 0.117),
        (1.485, 0.004, 0.193, 0.091),
        (1.522, 0.003, 0.092, 0.069),
        (1.552, 0.002, 0.064, 0.058),
    ]
)
long_sleeve = [
    (0.98, 0.309, 0.018, 0.030, 0.028),
    (1.05, 0.294, 0.012, 0.048, 0.044),
    (1.18, 0.266, 0.005, 0.054, 0.047),
    (1.30, 0.233, 0, 0.061, 0.059),
    (1.43, 0.189, 0, 0.074, 0.061),
    (1.487, 0.17, 0, 0.039, 0.038),
]
shirt = vertical(
    [
        (1.02, 0.008, 0.153, 0.104),
        (1.15, 0.018, 0.151, 0.104),
        (1.29, 0.024, 0.177, 0.113),
        (1.421, 0.011, 0.197, 0.105),
        (1.487, 0, 0.159, 0.070),
        (1.507, 0, 0.067, 0.057),
    ]
)
short_sleeve = [
    (1.30, 0.237, 0.0, 0.056, 0.054),
    (1.375, 0.209, 0.0, 0.065, 0.059),
    (1.433, 0.19, 0.0, 0.073, 0.057),
    (1.487, 0.17, 0, 0.039, 0.036),
]
add_model("Jacket", [tube(jacket), *pair(long_sleeve)], True)
add_model("Shirt", [tube(shirt), *pair(short_sleeve)], True)

waist = vertical(
    [
        (0.774, 0.0, 0.025, 0.076),
        (0.805, 0.0, 0.102, 0.101),
        (0.834, 0.0, 0.143, 0.105),
        (0.887, 0.004, 0.157, 0.108),
        (0.973, 0.004, 0.159, 0.107),
        (1.035, 0.005, 0.152, 0.112),
    ]
)
upper_legs = [
    (0.68, 0.080, 0.013, 0.071, 0.083),
    (0.75, 0.079, 0.012, 0.081, 0.094),
    (0.83, 0.076, 0.005, 0.087, 0.103),
    (0.903, 0.069, 0.003, 0.089, 0.106),
]
long_legs = [
    (0.13, 0.080, 0.020, 0.050, 0.049),
    (0.28, 0.078, 0.008, 0.054, 0.054),
    (0.45, 0.077, 0.013, 0.058, 0.056),
    (0.58, 0.080, 0.013, 0.064, 0.062),
]
add_model("Shorts", [tube(waist), *pair(upper_legs)], True)
add_model("Pants", [tube(waist), *pair(long_legs + upper_legs)], True)
add_model(
    "Skirt",
    [
        tube(
            vertical(
                [
                    (0.67, 0.017, 0.185, 0.106),
                    (0.795, 0.006, 0.170, 0.105),
                    (0.911, 0.004, 0.148, 0.104),
                    (1.041, 0.007, 0.143, 0.097),
                ]
            )
        )
    ],
    True,
)
add_model(
    "Dress",
    [
        tube(
            vertical(
                [
                    (0.58, 0.018, 0.196, 0.119),
                    (0.80, 0.011, 0.175, 0.110),
                    (0.96, 0.009, 0.147, 0.106),
                    (1.13, 0.021, 0.145, 0.103),
                    (1.37, 0.023, 0.186, 0.116),
                    (1.466, 0.009, 0.175, 0.081),
                    (1.518, 0, 0.075, 0.061),
                ]
            )
        ),
        *pair(short_sleeve),
    ],
    True,
)

shoe = [
    (0.027, 0.081, 0.066, 0.057, 0.110),
    (0.043, 0.081, 0.065, 0.061, 0.111),
    (0.080, 0.081, 0.058, 0.058, 0.098),
    (0.104, 0.081, 0.031, 0.055, 0.077),
    (0.140, 0.081, 0.011, 0.046, 0.051),
    (0.165, 0.081, 0.003, 0.041, 0.044),
]
sole = [
    (0.018, 0.081, 0.066, 0.056, 0.111),
    (0.025, 0.081, 0.067, 0.061, 0.117),
    (0.048, 0.081, 0.066, 0.063, 0.116),
]
add_model("Shoes", pair(shoe), True, True)
add_model("Soles", pair(sole))

materials = [
    {
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.84, 0.81, 0.76, 1],
            "metallicFactor": 0.03,
            "roughnessFactor": 0.67,
        }
    },
    *[
        {
            "pbrMetallicRoughness": {
                "baseColorFactor": [0.24, 0.27, 0.26, 1],
                "metallicFactor": 0,
                "roughnessFactor": 0.88,
            }
        }
        for _ in range(2)
    ],
]
gltf = {
    "asset": {"version": "2.0", "generator": "MoMo Studio"},
    "scene": 0,
    "scenes": [{"nodes": list(range(len(nodes)))}],
    "nodes": nodes,
    "meshes": meshes,
    "materials": materials,
    "accessors": accessors,
    "bufferViews": views,
    "buffers": [{"byteLength": len(buffer)}],
}
header = json.dumps(gltf, separators=(",", ":")).encode()
header += b" " * (-len(header) % 4)
blob = struct.pack("<4sII", b"glTF", 2, 28 + len(header) + len(buffer))
blob += struct.pack("<I4s", len(header), b"JSON") + header + struct.pack("<I4s", len(buffer), b"BIN\0") + buffer
target = Path(__file__).resolve().parents[1] / "public" / "studio" / "mannequin.glb"
target.parent.mkdir(parents=True, exist_ok=True)
target.write_bytes(blob)
