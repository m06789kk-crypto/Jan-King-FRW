import bpy
import math
import os
import shutil
from mathutils import Vector, Euler

# =========================================================
# Girl with a Pearl Earring - Stylized Primitive Model
# Blender 5.2 / bpy
# 头部: 球体 | 头巾: 多个圆环堆叠 | 脖子围圈: Torus
# 衣服: 圆锥 | 小鼻子: 压扁方块
# =========================================================

DESKTOP_DIR = r"C:\Users\00\Desktop"
BLEND_PATH = r"D:\king\girl_with_pearl_earring.blend"
PREVIEW_PATH = r"D:\king\girl_with_pearl_earring_preview.png"
SCRIPT_PATH = r"D:\king\girl_with_pearl_earring.py"


def srgb_to_linear(c):
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_to_rgba(hex_str, alpha=1.0):
    h = hex_str.lstrip('#')
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0
    return (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), alpha)


def make_material(name, hex_color, roughness=0.45, metallic=0.0, specular=0.5,
                  coat_weight=0.0, coat_roughness=0.15, sheen_weight=0.0,
                  emission_hex=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name=name)
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is None:
        bsdf = mat.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
    inp = bsdf.inputs
    inp["Base Color"].default_value = hex_to_rgba(hex_color)
    inp["Roughness"].default_value = roughness
    inp["Metallic"].default_value = metallic
    for key in ("Specular IOR Level", "Specular"):
        if key in inp:
            inp[key].default_value = specular
            break
    if "Coat Weight" in inp:
        inp["Coat Weight"].default_value = coat_weight
        inp["Coat Roughness"].default_value = coat_roughness
    if "Sheen Weight" in inp:
        inp["Sheen Weight"].default_value = sheen_weight
    if emission_hex and "Emission Color" in inp:
        inp["Emission Color"].default_value = hex_to_rgba(emission_hex)
        if "Emission Strength" in inp:
            inp["Emission Strength"].default_value = emission_strength
    return mat


def assign_mat(obj, mat):
    if obj.data.materials:
        obj.data.materials[0] = mat
    else:
        obj.data.materials.append(mat)


def shade_smooth(obj):
    if obj.type == 'MESH':
        for p in obj.data.polygons:
            p.use_smooth = True


def add_bevel(obj, width=0.02, segments=3):
    if obj.type != 'MESH':
        return
    mod = obj.modifiers.new("SoftBevel", 'BEVEL')
    mod.width = width
    mod.segments = segments
    mod.limit_method = 'ANGLE'


def look_at(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    col = bpy.data.collections.new("GirlWithPearlEarring")
    scene.collection.children.link(col)

    def to_col(obj):
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        col.objects.link(obj)
        return obj

    # ---------------- Materials ----------------
    m_skin = make_material("Skin_Warm", "#E6B8A8", roughness=0.52, specular=0.32)
    m_skin_shadow = make_material("Skin_NeckShadow", "#C98E7C", roughness=0.55, specular=0.28)
    m_eye_white = make_material("Eye_White", "#F2EDE4", roughness=0.26, specular=0.5, coat_weight=0.2)
    m_iris = make_material("Eye_Iris", "#6B4A2A", roughness=0.22, specular=0.6, coat_weight=0.4)
    m_pupil = make_material("Eye_Pupil", "#120C08", roughness=0.14, specular=0.7, coat_weight=0.6)
    m_mouth = make_material("Lip_Soft", "#D4735E", roughness=0.42, specular=0.35)

    m_turban_blue = make_material("Turban_RoyalBlue", "#1946C2", roughness=0.36, specular=0.48, sheen_weight=0.25)
    m_turban_blue_dark = make_material("Turban_BlueShadow", "#102E86", roughness=0.42, specular=0.38)
    m_turban_yellow = make_material("Turban_GoldenYellow", "#E2A94E", roughness=0.40, specular=0.42)
    m_turban_orange = make_material("Turban_CoralOrange", "#DF7C46", roughness=0.40, specular=0.42)
    m_scarf_orange = make_material("Scarf_BurntOrange", "#C4571F", roughness=0.50, specular=0.32)
    m_scarf_yellow = make_material("Scarf_Ochre", "#C89A42", roughness=0.50, specular=0.32)

    m_pearl = make_material("Pearl_Lustre", "#E8EAEF", roughness=0.16, metallic=0.28,
                            specular=0.8, coat_weight=0.75, coat_roughness=0.08)
    m_collar_white = make_material("Collar_PearlWhite", "#E2E4E8", roughness=0.24, metallic=0.18,
                                   specular=0.65, coat_weight=0.45, coat_roughness=0.14)
    m_collar_orange = make_material("Collar_BurntOrange", "#D06B38", roughness=0.40, specular=0.42)
    m_dress = make_material("Dress_GoldOchre", "#C9953A", roughness=0.46, specular=0.38)
    m_dress_dark = make_material("Dress_ShadowFold", "#8A6224", roughness=0.52, specular=0.30)

    # ---------------- 1. Dress (cone) ----------------
    bpy.ops.mesh.primitive_cone_add(
        vertices=64, radius1=1.02, radius2=0.42, depth=1.42,
        location=(0.10, 0.03, 0.02)
    )
    dress = to_col(bpy.context.active_object)
    dress.name = "Dress_Cone"
    dress.rotation_euler = (math.radians(2), math.radians(-4), 0)
    shade_smooth(dress)
    assign_mat(dress, m_dress)

    # subtle shoulder fold shadow plane
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=48, ring_count=24, radius=0.62,
        location=(0.26, 0.20, 0.46)
    )
    fold = to_col(bpy.context.active_object)
    fold.name = "Dress_ShoulderFold"
    fold.scale = (0.85, 0.35, 0.55)
    shade_smooth(fold)
    assign_mat(fold, m_dress_dark)

    # ---------------- 2. Neck + collar torus rings ----------------
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=48, radius=0.30, depth=0.46,
        location=(0.02, 0.00, 1.05)
    )
    neck = to_col(bpy.context.active_object)
    neck.name = "Neck"
    neck.rotation_euler = (math.radians(4), math.radians(-12), 0)
    shade_smooth(neck)
    assign_mat(neck, m_skin_shadow)

    # lower burnt-orange collar torus
    bpy.ops.mesh.primitive_torus_add(
        major_segments=64, minor_segments=28,
        major_radius=0.46, minor_radius=0.185,
        location=(0.06, -0.02, 0.70)
    )
    collar_o = to_col(bpy.context.active_object)
    collar_o.name = "Collar_Torus_Orange"
    collar_o.rotation_euler = (math.radians(9), math.radians(-16), 0)
    shade_smooth(collar_o)
    assign_mat(collar_o, m_collar_orange)

    # upper pearl-white collar torus
    bpy.ops.mesh.primitive_torus_add(
        major_segments=64, minor_segments=28,
        major_radius=0.365, minor_radius=0.135,
        location=(0.02, -0.04, 0.93)
    )
    collar_w = to_col(bpy.context.active_object)
    collar_w.name = "Collar_Torus_White"
    collar_w.rotation_euler = (math.radians(11), math.radians(-18), 0)
    shade_smooth(collar_w)
    assign_mat(collar_w, m_collar_white)

    # ---------------- 3. Head rig ----------------
    rig = bpy.data.objects.new("Head_Rig", None)
    rig.location = (-0.10, -0.03, 1.66)
    rig.rotation_euler = (math.radians(2), math.radians(13), math.radians(-24))
    col.objects.link(rig)

    def to_head(obj):
        to_col(obj)
        obj.parent = rig
        return obj

    # head sphere
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=64, ring_count=32, radius=0.605,
        location=(0, 0, 0)
    )
    head = to_head(bpy.context.active_object)
    head.name = "Head_Sphere"
    head.scale = (0.96, 0.98, 1.02)
    shade_smooth(head)
    assign_mat(head, m_skin)

    # cheeks/jaw soft volume (still sphere-based)
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=48, ring_count=24, radius=0.40,
        location=(0.02, -0.16, -0.22)
    )
    jaw = to_head(bpy.context.active_object)
    jaw.name = "Jaw_SoftSphere"
    jaw.scale = (0.92, 0.88, 0.72)
    shade_smooth(jaw)
    assign_mat(jaw, m_skin)

    # ---------------- 4. Eyes ----------------
    def add_eye(side, x, y, z, r_white, r_pupil):
        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=48, ring_count=24, radius=r_white,
            location=(x, y, z)
        )
        w = to_head(bpy.context.active_object)
        w.name = f"Eye_{side}_White"
        shade_smooth(w)
        assign_mat(w, m_eye_white)

        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=32, ring_count=16, radius=r_pupil * 1.35,
            location=(x * 0.94, y - r_white * 0.72, z - 0.005)
        )
        ir = to_head(bpy.context.active_object)
        ir.name = f"Eye_{side}_Iris"
        shade_smooth(ir)
        assign_mat(ir, m_iris)

        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=32, ring_count=16, radius=r_pupil,
            location=(x * 0.94, y - r_white * 0.92, z - 0.005)
        )
        p = to_head(bpy.context.active_object)
        p.name = f"Eye_{side}_Pupil"
        shade_smooth(p)
        assign_mat(p, m_pupil)

    add_eye("R", -0.30, -0.505, 0.155, 0.190, 0.092)
    add_eye("L", 0.245, -0.505, 0.145, 0.210, 0.102)

    # ---------------- 5. Nose (flattened cube) ----------------
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-0.035, -0.585, 0.005))
    nose = to_head(bpy.context.active_object)
    nose.name = "Nose_FlattenedCube"
    nose.scale = (0.082, 0.170, 0.150)
    nose.rotation_euler = (math.radians(-32), 0, math.radians(6))
    assign_mat(nose, m_skin)
    add_bevel(nose, 0.012, 2)

    # ---------------- 6. Mouth ----------------
    cu = bpy.data.curves.new("MouthCurve", type='CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = 0.016
    cu.bevel_resolution = 6
    cu.use_fill_caps = True
    sp = cu.splines.new('BEZIER')
    sp.bezier_points.add(2)
    pts = [
        ((-0.050, 0.0, 0.022), (-0.066, 0.0, 0.038), (-0.036, 0.0, 0.0)),
        ((0.0, -0.008, -0.016), (-0.022, -0.008, -0.016), (0.022, -0.008, -0.016)),
        ((0.050, 0.0, 0.022), (0.036, 0.0, 0.0), (0.066, 0.0, 0.038)),
    ]
    for i, (co, hl, hr) in enumerate(pts):
        bp = sp.bezier_points[i]
        bp.co = Vector(co)
        bp.handle_left = Vector(hl)
        bp.handle_right = Vector(hr)
    mouth = bpy.data.objects.new("Mouth_Smile", cu)
    mouth.location = (-0.03, -0.555, -0.245)
    mouth.rotation_euler = (math.radians(14), 0, 0)
    col.objects.link(mouth)
    mouth.parent = rig
    assign_mat(mouth, m_mouth)

    # ---------------- 7. Turban (stacked torus rings, rising up) ----------------
    # axis tilts slightly back and to the right; rings climb upward like reference
    turret_euler = Euler((math.radians(-14), math.radians(10), 0), 'XYZ')
    axis = Vector((0, 0, 1))
    axis.rotate(turret_euler)
    base = Vector((0.02, 0.10, 0.30))

    rings = [
        ("Turban_Ring_Blue",     0.500, 0.250, 0.00, m_turban_blue),
        ("Turban_Ring_BlueDark", 0.455, 0.150, 0.20, m_turban_blue_dark),
        ("Turban_Ring_Yellow",   0.390, 0.175, 0.42, m_turban_yellow),
        ("Turban_Ring_Orange",   0.260, 0.145, 0.62, m_turban_orange),
    ]
    for name, R, r, dist, mat in rings:
        bpy.ops.mesh.primitive_torus_add(
            major_segments=64, minor_segments=28,
            major_radius=R, minor_radius=r,
            location=base + axis * dist
        )
        o = to_head(bpy.context.active_object)
        o.name = name
        o.rotation_euler = turret_euler
        shade_smooth(o)
        assign_mat(o, mat)

    # ---------------- 8. Pearl earring ----------------
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=48, ring_count=24, radius=0.128,
        location=(0.545, 0.02, -0.185)
    )
    pearl = to_head(bpy.context.active_object)
    pearl.name = "Pearl_Earring"
    shade_smooth(pearl)
    assign_mat(pearl, m_pearl)

    # ---------------- 9. Hanging scarf tail (orange + ochre) ----------------
    # upper segment tucked behind head, lower ochre tip hanging down
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.60, 0.30, 1.92))
    st = to_col(bpy.context.active_object)
    st.name = "Scarf_Tail_Orange_Upper"
    st.scale = (0.30, 0.11, 0.80)
    st.rotation_euler = (math.radians(-6), math.radians(16), math.radians(-8))
    assign_mat(st, m_scarf_orange)
    add_bevel(st, 0.03, 3)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.86, 0.30, 1.32))
    sb = to_col(bpy.context.active_object)
    sb.name = "Scarf_Tail_Ochre_Lower"
    sb.scale = (0.30, 0.12, 0.42)
    sb.rotation_euler = (math.radians(-6), math.radians(16), math.radians(-8))
    assign_mat(sb, m_scarf_yellow)
    add_bevel(sb, 0.03, 3)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.93, 0.30, 0.98))
    st2 = to_col(bpy.context.active_object)
    st2.name = "Scarf_Tail_Orange_Tip"
    st2.scale = (0.28, 0.11, 0.26)
    st2.rotation_euler = (math.radians(-6), math.radians(16), math.radians(-8))
    assign_mat(st2, m_scarf_orange)
    add_bevel(st2, 0.03, 3)

    # ---------------- 10. World: pure black ----------------
    world = bpy.data.worlds.new("VoidBlack")
    scene.world = world
    if hasattr(world, "use_nodes"):
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0, 0, 0, 1)
        bg.inputs["Strength"].default_value = 0.0

    # ---------------- 11. Lights (Vermeer-like) ----------------
    def area(name, energy, size, color, loc, target):
        d = bpy.data.lights.new(name, type='AREA')
        d.energy = energy
        d.size = size
        d.color = color
        o = bpy.data.objects.new(name, d)
        o.location = loc
        col.objects.link(o)
        look_at(o, target)
        return o

    area("Key_Warm", 210.0, 2.4, (1.0, 0.955, 0.90), (-2.2, -3.1, 3.6), (0.0, 0.0, 1.5))
    area("Fill_Cool", 26.0, 3.5, (0.86, 0.91, 1.0), (3.2, -2.4, 1.7), (0.0, 0.0, 1.4))
    area("Rim_Soft", 55.0, 2.0, (1.0, 0.95, 0.88), (1.6, 1.3, 3.9), (0.1, 0.1, 1.9))

    # ---------------- 12. Camera (portrait framing) ----------------
    cd = bpy.data.cameras.new("PortraitCam")
    cd.lens = 78.0
    cam = bpy.data.objects.new("PortraitCam", cd)
    cam.location = (0.02, -5.6, 1.52)
    col.objects.link(cam)
    look_at(cam, (0.06, 0.0, 1.50))
    scene.camera = cam

    # ---------------- 13. Render settings ----------------
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 96
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1170
    scene.render.resolution_y = 1206
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    try:
        scene.view_settings.view_transform = 'AgX'
    except Exception:
        pass

    os.makedirs(os.path.dirname(BLEND_PATH), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
    print("SAVED_BLEND:", BLEND_PATH)

    scene.render.filepath = PREVIEW_PATH
    bpy.ops.render.render(write_still=True)
    print("RENDERED:", PREVIEW_PATH)

    # copy deliverables to Desktop
    try:
        if os.path.isdir(DESKTOP_DIR):
            shutil.copy2(BLEND_PATH, os.path.join(DESKTOP_DIR, os.path.basename(BLEND_PATH)))
            shutil.copy2(PREVIEW_PATH, os.path.join(DESKTOP_DIR, os.path.basename(PREVIEW_PATH)))
            shutil.copy2(SCRIPT_PATH, os.path.join(DESKTOP_DIR, os.path.basename(SCRIPT_PATH)))
            print("COPIED_TO_DESKTOP:", DESKTOP_DIR)
    except Exception as e:
        print("DESKTOP_COPY_WARN:", e)


if __name__ == "__main__":
    build()