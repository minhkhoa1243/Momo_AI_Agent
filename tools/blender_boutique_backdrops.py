"""
Render các ảnh nền "boutique" cho web A (role-a-web/public/blender-icons/) — cùng một cửa hàng với
store-backdrop-3d.png của Style Studio, chỉ khác góc/khu vực, để chuyển tab có cảm giác đi trong 1 không gian:

  chat-lounge-3d.webp     Chat         góc lounge tư vấn: ghế bành, bàn trà, cây, cửa sổ vòm, kệ đồ gấp
  saved-wardrobe-3d.webp  Saved        tủ đồ: 2 kệ ô vuông chứa đồ gấp/hộp giày, hốc vòm giữa có thanh treo
  login-entrance-3d.webp  Đăng nhập    lối vào phòng thử: cửa vòm có rèm, gương bầu dục, ghế dài + túi mua sắm
  chat-bubble-glass.webp  Icon Liquid Glass bong bóng chat (nền trong suốt) cho màn hình chat trống

Chạy (Blender 4.2+ / 5.x, không cần GUI):
  blender -b --factory-startup -P tools/blender_boutique_backdrops.py -- role-a-web/public/blender-icons [samples] [scene_chat,scene_saved,…]
"""
import math
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(argv[0] if argv else "role-a-web/public/blender-icons")
SAMPLES = int(argv[1]) if len(argv) > 1 else 96
ONLY = set(argv[2].split(",")) if len(argv) > 2 else None
os.makedirs(OUT, exist_ok=True)

# Bảng màu chung với Style Studio (tường kem, sàn greige, sage, xanh xám, blush, đồng thau)
WALL = (0.93, 0.915, 0.895)
FLOOR = (0.86, 0.85, 0.83)
SAGE = (0.62, 0.71, 0.63)
SAGE_DEEP = (0.42, 0.55, 0.46)
BLUEGREY = (0.66, 0.72, 0.78)
CREAM = (0.95, 0.94, 0.91)
BLUSH = (0.90, 0.76, 0.72)
CORAL = (0.93, 0.46, 0.37)
OAK = (0.78, 0.66, 0.52)
BRASS = (0.80, 0.68, 0.50)
TRAVERTINE = (0.87, 0.83, 0.77)
LEAF = (0.33, 0.47, 0.36)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = SAMPLES
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 1600, 900
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "WEBP"
    sc.render.image_settings.quality = 84
    sc.render.image_settings.color_mode = "RGB"
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Base Contrast" if "AgX - Base Contrast" in [
        i.identifier for i in sc.view_settings.bl_rna.properties["look"].enum_items] else "None"
    sc.view_settings.exposure = -0.15
    world = bpy.data.worlds.new("World")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.92, 0.92, 0.9, 1)
    bg.inputs[1].default_value = 0.55
    return sc


_mats = {}


def mat(name, color, rough=0.7, metal=0.0, trans=0.0, emit=0.0, ior=1.45, alpha=1.0):
    key = (name, color, rough, metal, trans, emit)
    if key in _mats and _mats[key].name in bpy.data.materials:
        return _mats[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    p.inputs["IOR"].default_value = ior
    p.inputs["Transmission Weight"].default_value = trans
    if alpha < 1:
        p.inputs["Alpha"].default_value = alpha
    if emit:
        p.inputs["Emission Color"].default_value = (*color, 1)
        p.inputs["Emission Strength"].default_value = emit
    _mats[key] = m
    return m


def _finish(obj, material, bevel=0.0, smooth=False):
    if material:
        obj.data.materials.append(material)
    if bevel:
        mod = obj.modifiers.new("Bevel", "BEVEL")
        mod.width = bevel
        mod.segments = 4
        mod.limit_method = "ANGLE"
    if smooth:
        for poly in obj.data.polygons:
            poly.use_smooth = True
    return obj


def box(size, loc, material, bevel=0.03, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    return _finish(o, material, bevel, smooth=bevel > 0)


def cyl(r, h, loc, material, verts=64, rot=(0, 0, 0), bevel=0.0, scale=None):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, vertices=verts, location=loc, rotation=rot)
    o = bpy.context.active_object
    if scale:
        o.scale = scale
        bpy.ops.object.transform_apply(scale=True)
    return _finish(o, material, bevel, smooth=True)


def sphere(r, loc, material, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=48, ring_count=24)
    o = bpy.context.active_object
    o.scale = scale
    bpy.ops.object.transform_apply(scale=True)
    return _finish(o, material, smooth=True)


def torus(R, r, loc, material, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=R, minor_radius=r, location=loc, rotation=rot, major_segments=48, minor_segments=16)
    return _finish(bpy.context.active_object, material, smooth=True)


def area_light(loc, size, energy, rot=(0, 0, 0), color=(1, 0.97, 0.93), shape="RECTANGLE", size_y=None):
    d = bpy.data.lights.new("Area", "AREA")
    d.energy = energy
    d.color = color
    d.shape = shape
    d.size = size
    if size_y:
        d.size_y = size_y
    o = bpy.data.objects.new("Area", d)
    o.location = loc
    o.rotation_euler = rot
    o.visible_camera = False  # đèn không lộ trong ảnh (tránh lóa)
    bpy.context.collection.objects.link(o)
    return o


def arch_panel(x, y, w, h, material, thickness=0.02, segs=32):
    """Tấm hình vòm (chữ nhật + bán nguyệt) liền 1 mặt — không chồng khối như rect + đĩa."""
    import bmesh
    me = bpy.data.meshes.new("arch")
    bm = bmesh.new()
    r = w / 2
    pts = [(x - r, 0.0), (x + r, 0.0)]
    for i in range(segs + 1):
        a = math.pi * i / segs
        pts.append((x + r * math.cos(a), h + r * math.sin(a)))
    vs = [bm.verts.new((px, y, pz)) for px, pz in pts]
    bm.faces.new(vs)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new("arch", me)
    bpy.context.collection.objects.link(o)
    sol = o.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = thickness
    return _finish(o, material)


def camera(loc=(0, -7.2, 1.55), focus=2.6, fstop=0.9, lens=34, tilt=88):
    d = bpy.data.cameras.new("Cam")
    d.lens = lens
    d.dof.use_dof = True
    d.dof.focus_distance = focus
    d.dof.aperture_fstop = fstop
    o = bpy.data.objects.new("Cam", d)
    o.location = loc
    o.rotation_euler = (math.radians(tilt), 0, 0)
    bpy.context.collection.objects.link(o)
    bpy.context.scene.camera = o
    return o


def room(wall=WALL, floor=FLOOR):
    """Tường sau ở y=3, sàn ở z=0, len chân tường + ánh sáng trần dịu giống store-backdrop."""
    box((24, 0.2, 9), (0, 3.1, 4.5), mat("wall", wall, 0.92), bevel=0)
    box((24, 14, 0.2), (0, -3, -0.1), mat("floor", floor, 0.55), bevel=0)
    box((24, 0.04, 0.12), (0, 2.98, 0.06), mat("skirting", tuple(c * 0.97 for c in wall), 0.8), bevel=0)
    area_light((0, -1.0, 5.2), 9, 900, size_y=6)
    area_light((0, -6.5, 2.4), 6, 260, rot=(math.radians(90), 0, 0))
    area_light((-5.5, 0, 2.4), 4, 180, rot=(0, math.radians(-90), 0))
    area_light((5.5, 0, 2.4), 4, 180, rot=(0, math.radians(90), 0))


def folded_stack(x, y, z, colors, w=0.42, d=0.32, h=0.075):
    for i, c in enumerate(colors):
        box((w - 0.01 * (i % 2), d, h), (x + 0.01 * ((i * 7) % 3 - 1), y, z + h / 2 + i * (h + 0.004)), mat(f"cloth{c}", c, 0.95), bevel=0.025)


def arch_window(x, z0, w, h, depth_y=2.99, strength=6.0, color=(1.0, 0.98, 0.94)):
    """Ô cửa vòm phát sáng (rect + nửa đĩa) — ánh sáng ban ngày hắt vào phòng."""
    m = mat("window", color, emit=strength)
    o = arch_panel(x, depth_y, w, h, m)
    o.location.z = z0
    frame = mat("frame", tuple(c * 0.92 for c in WALL), 0.6)
    box((0.05, 0.05, h + w / 2), (x, depth_y - 0.03, z0 + (h + w / 2) / 2), frame, bevel=0.01)
    box((w, 0.05, 0.05), (x, depth_y - 0.03, z0 + h * 0.55), frame, bevel=0.01)
    area_light((x, depth_y - 0.35, z0 + h * 0.6), w, 140, rot=(math.radians(-90), 0, 0), color=(1, 0.95, 0.88))


def plant(x, y, scale=1.0, pot=CORAL):
    cyl(0.26 * scale, 0.5 * scale, (x, y, 0.25 * scale), mat("pot", tuple(c * 0.9 + 0.08 for c in pot), 0.6), bevel=0.02)
    leaf = mat("leaf", LEAF, 0.55)
    for i, (dx, dz, s) in enumerate([(0, 1.1, 0.42), (-0.22, 1.45, 0.36), (0.2, 1.6, 0.34), (-0.05, 1.95, 0.3), (0.18, 2.15, 0.22), (-0.2, 1.05, 0.3)]):
        sphere(s * scale, (x + dx * scale, y + (i % 2) * 0.08, dz * scale), leaf, scale=(1, 0.85, 1.25))
    cyl(0.02, 1.5 * scale, (x, y, 1.0 * scale), mat("stem", (0.42, 0.34, 0.25), 0.8))


def lounge_chair(x, y, color):
    m = mat("chair", color, 0.85)
    box((1.15, 0.95, 0.38), (x, y, 0.36), m, bevel=0.14)
    box((1.15, 0.32, 0.8), (x, y + 0.42, 0.78), m, bevel=0.15)
    box((0.26, 0.95, 0.56), (x - 0.5, y, 0.5), m, bevel=0.12)
    box((0.26, 0.95, 0.56), (x + 0.5, y, 0.5), m, bevel=0.12)
    for dx in (-0.45, 0.45):
        for dy in (-0.35, 0.35):
            cyl(0.03, 0.18, (x + dx, y + dy, 0.09), mat("leg", OAK, 0.5))


def scene_chat():
    reset()
    room()
    camera()
    # Trái: ghế bành sage + bàn trà travertine + đèn thả + cây cao
    lounge_chair(-3.75, 0.85, SAGE)
    cyl(0.55, 0.06, (-2.45, 0.15, 0.55), mat("table", TRAVERTINE, 0.35), bevel=0.02)
    cyl(0.12, 0.52, (-2.45, 0.15, 0.26), mat("tablebase", TRAVERTINE, 0.4))
    cyl(0.07, 0.12, (-2.3, 0.05, 0.64), mat("cup", CREAM, 0.25), bevel=0.01)
    torus(0.04, 0.012, (-2.22, 0.05, 0.65), mat("cup", CREAM, 0.25), rot=(math.radians(90), 0, 0))
    box((0.28, 0.2, 0.05), (-2.6, 0.25, 0.6), mat("book", BLUSH, 0.8), bevel=0.01)
    cyl(0.006, 2.2, (-2.45, 0.15, 3.5), mat("cord", (0.2, 0.2, 0.2), 0.5))
    sphere(0.24, (-2.45, 0.15, 2.35), mat("pendant", (1.0, 0.94, 0.84), emit=5.0), scale=(1, 1, 0.72))
    plant(-5.0, 2.0, 1.1)
    # Phải: cửa sổ vòm + kệ gỗ thấp với đồ gấp, bình hoa, hộp
    arch_window(3.3, 0.9, 1.5, 1.9, strength=2.2)
    box((2.3, 0.5, 0.72), (4.35, 2.6, 0.36), mat("console", OAK, 0.55), bevel=0.03)
    folded_stack(3.75, 2.55, 0.72, [SAGE, CREAM, BLUEGREY, BLUSH])
    folded_stack(4.35, 2.55, 0.72, [CREAM, SAGE_DEEP, CREAM])
    cyl(0.11, 0.42, (5.0, 2.6, 0.93), mat("vase", CREAM, 0.3), bevel=0.02)
    for i, dz in enumerate((1.25, 1.35, 1.2)):
        sphere(0.06, (4.98 + 0.06 * (i - 1), 2.6, dz), mat("bloom", CORAL, 0.6))
    cyl(1.6, 0.012, (-2.8, 0.5, 0.006), mat("rug", (0.9, 0.88, 0.84), 0.95))
    return "chat-lounge-3d.webp"


def cubby_shelf(cx, colors_seed):
    oak = mat("shelf", (0.9, 0.87, 0.82), 0.6)
    W, H, D = 2.3, 3.0, 0.5
    y = 2.72
    box((W, D, 0.05), (cx, y, H), oak, bevel=0.01)
    box((W, D, 0.05), (cx, y, 0.08), oak, bevel=0.01)
    rows, cols = 4, 3
    for r in range(1, rows):
        box((W, D, 0.04), (cx, y, 0.08 + r * (H - 0.08) / rows), oak, bevel=0.01)
    for c in range(cols + 1):
        box((0.04, D, H), (cx - W / 2 + c * W / cols, y, H / 2 + 0.04), oak, bevel=0.01)
    box((W, 0.02, H), (cx, y + D / 2, H / 2 + 0.04), mat("shelfback", (0.88, 0.86, 0.82), 0.8), bevel=0)
    palette = [SAGE, CREAM, BLUEGREY, BLUSH, SAGE_DEEP, CREAM, (0.78, 0.74, 0.68)]
    k = colors_seed
    for r in range(rows):
        for c in range(cols):
            x = cx - W / 2 + (c + 0.5) * W / cols
            z = 0.1 + r * (H - 0.08) / rows
            kind = (k + r * 3 + c) % 4
            if kind in (0, 1):
                folded_stack(x, y - 0.02, z, [palette[(k + i + r + c) % len(palette)] for i in range(3 + (r + c) % 2)], w=0.5, d=0.34, h=0.08)
            elif kind == 2:
                box((0.52, 0.34, 0.2), (x, y - 0.02, z + 0.11), mat("shoebox", (0.84, 0.78, 0.7), 0.7), bevel=0.01)
                box((0.52, 0.34, 0.18), (x, y - 0.02, z + 0.31), mat("shoebox2", CREAM, 0.7), bevel=0.01)
            else:
                sphere(0.2, (x, y - 0.04, z + 0.12), mat("hat", (0.86, 0.79, 0.66), 0.85), scale=(1.3, 1.3, 0.55))
                cyl(0.13, 0.14, (x, y - 0.04, z + 0.2), mat("hat", (0.86, 0.79, 0.66), 0.85))


def scene_saved():
    reset()
    room()
    camera()
    cubby_shelf(-4.15, 0)
    cubby_shelf(4.15, 2)
    # Giữa: hốc vòm nhẹ trên tường + thanh treo đồng thau với vài móc áo
    niche = mat("niche", (0.9, 0.885, 0.86), 0.95)
    arch_panel(0, 2.99, 2.6, 2.0, niche)
    cyl(0.018, 2.2, (0, 2.8, 2.15), mat("rail", BRASS, 0.3, metal=1.0), rot=(0, math.radians(90), 0))
    for i, (x, c) in enumerate([(-0.6, BLUEGREY), (-0.1, CREAM), (0.4, SAGE)]):
        box((0.5, 0.08, 0.95), (x, 2.78, 1.6), mat(f"hang{i}", c, 0.95), bevel=0.06)
    cyl(1.9, 0.012, (0, 0.6, 0.006), mat("rug", (0.91, 0.89, 0.85), 0.95))
    box((1.4, 0.5, 0.42), (0, 1.3, 0.21), mat("ottoman", BLUSH, 0.85), bevel=0.15)
    return "saved-wardrobe-3d.webp"


def curtain(x0, x1, z_top, h, y, color, folds=9):
    """Rèm sóng: lưới phẳng được uốn theo sin trên trục y."""
    import bmesh
    me = bpy.data.meshes.new("curtain")
    bm = bmesh.new()
    nx, nz = 60, 2
    verts = []
    for j in range(nz + 1):
        row = []
        for i in range(nx + 1):
            t = i / nx
            x = x0 + (x1 - x0) * t
            dy = 0.07 * math.sin(t * folds * 2 * math.pi)
            row.append(bm.verts.new((x, y + dy, z_top - h * j / nz)))
        verts.append(row)
    for j in range(nz):
        for i in range(nx):
            bm.faces.new((verts[j][i], verts[j][i + 1], verts[j + 1][i + 1], verts[j + 1][i]))
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new("curtain", me)
    bpy.context.collection.objects.link(o)
    sol = o.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = 0.02
    return _finish(o, mat("curtain", color, 0.9), smooth=True)


def scene_login():
    reset()
    room()
    camera()
    # Giữa: cửa vòm phòng thử, bên trong sáng ấm + rèm vén 2 bên
    glow = mat("fitting-glow", (1.0, 0.93, 0.86), emit=1.4)
    arch_panel(0, 2.99, 1.9, 2.2, glow)
    trim = mat("trim", BRASS, 0.35, metal=0.9)
    box((0.04, 0.05, 2.2), (-0.97, 2.95, 1.1), trim, bevel=0.005)
    box((0.04, 0.05, 2.2), (0.97, 2.95, 1.1), trim, bevel=0.005)
    torus(0.97, 0.022, (0, 2.95, 2.2), trim, rot=(math.radians(90), 0, 0))
    curtain(-0.95, -0.45, 2.25, 2.2, 2.85, BLUSH, folds=5)
    curtain(0.45, 0.95, 2.25, 2.2, 2.85, BLUSH, folds=5)
    area_light((0, 2.5, 1.5), 1.6, 120, rot=(math.radians(-90), 0, 0), color=(1, 0.9, 0.82))
    # Trái: gương bầu dục đứng, khung đồng thau
    cyl(0.62, 0.06, (-3.6, 2.6, 1.35), trim, rot=(math.radians(80), 0, 0), scale=(0.62, 1.0, 1.65))
    cyl(0.58, 0.07, (-3.6, 2.57, 1.35), mat("mirror", (0.95, 0.95, 0.95), 0.03, metal=1.0), rot=(math.radians(80), 0, 0), scale=(0.6, 1.0, 1.62))
    plant(-5.1, 2.1, 1.0, pot=CREAM)
    # Phải: ghế dài + bàn tròn nhỏ + túi mua sắm sage/coral
    box((1.9, 0.55, 0.12), (3.7, 2.2, 0.48), mat("bench", OAK, 0.5), bevel=0.03)
    for dx in (-0.8, 0.8):
        box((0.06, 0.45, 0.42), (3.7 + dx, 2.2, 0.21), mat("leg", OAK, 0.5), bevel=0.01)
    box((1.6, 0.42, 0.12), (3.7, 2.2, 0.6), mat("cushion", SAGE, 0.9), bevel=0.05)
    for x, c in ((2.55, SAGE_DEEP), (2.95, CORAL)):
        box((0.36, 0.16, 0.44), (x, 1.6, 0.22), mat(f"bag{c}", c, 0.75), bevel=0.01)
        torus(0.1, 0.01, (x, 1.6, 0.48), mat("handle", CREAM, 0.6), rot=(math.radians(90), 0, 0))
    plant(5.2, 2.2, 0.9, pot=BLUEGREY)
    cyl(1.5, 0.012, (0, 0.8, 0.006), mat("rug", (0.91, 0.89, 0.85), 0.95))
    return "login-entrance-3d.webp"


def scene_bubble():
    """Icon Liquid Glass: bong bóng chat kính + lõi blush + 3 chấm (giống shuffle-orb-3d.png)."""
    sc = reset()
    sc.render.resolution_x = sc.render.resolution_y = 512
    sc.render.film_transparent = True
    sc.render.image_settings.color_mode = "RGBA"
    sc.cycles.transparent_max_bounces = 16
    sc.view_settings.exposure = 0.7
    sc.world.node_tree.nodes["Background"].inputs[0].default_value = (1, 1, 1, 1)
    sc.world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    glass = mat("glass", (0.86, 0.95, 0.9), 0.05, trans=1.0, ior=1.32)
    # Thân bong bóng: khối tròn dẹt bo góc
    sphere(1.0, (0, 0, 0.1), glass, scale=(1.25, 0.55, 0.95))
    # "đuôi" kiểu bong bóng suy nghĩ: 2 giọt kính nhỏ dần về góc dưới trái
    sphere(0.2, (-1.02, 0, -0.64), glass, scale=(1, 0.8, 1))
    sphere(0.11, (-1.32, 0, -0.9), glass, scale=(1, 0.8, 1))
    core = mat("core", (0.96, 0.72, 0.68), 0.35, trans=0.25)
    for x in (-0.45, 0.0, 0.45):
        sphere(0.17, (x, 0, 0.1), core)
    d = bpy.data.cameras.new("Cam")
    d.lens = 70
    cam = bpy.data.objects.new("Cam", d)
    cam.location = (1.2, -6.2, 1.2)
    cam.rotation_euler = (math.radians(80), 0, math.radians(11))
    bpy.context.collection.objects.link(cam)
    sc.camera = cam
    area_light((2, -3, 4), 4, 600)
    area_light((-3, -2, 1), 3, 220, rot=(0, math.radians(-60), 0))
    area_light((0, 3, 2), 4, 300, rot=(math.radians(-110), 0, 0))
    return "chat-bubble-glass.webp"


for fn in (scene_chat, scene_saved, scene_login, scene_bubble):
    if ONLY and fn.__name__ not in ONLY:
        continue
    _mats.clear()
    name = fn()
    path = os.path.join(OUT, name)
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("RENDERED", path)
