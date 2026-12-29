extends Node3D
## Face Rigger — parametric head & face simulation (Godot 4.8, Web-ready).
##
## The default parameter values are a likeness read from the reference
## portraits in assets/reference/: a broad, full-cheeked head, high broad
## forehead, heavy brows, small hooded eyes, a large nose, a gentle
## closed-mouth smile, and a salt-and-pepper moustache + goatee.
## Hair in the photos is short, swept back, brown going grey; the beard
## is greyer than the hair. Surgical caps (Batman / Spider-Man / pirate /
## Ghibli) and glasses worn up on the head appear across the photos and
## are included as toggles.
##
## Everything (head mesh, features, UI sliders) is built in code so the
## project exports cleanly to Web with the standard 4.8 export templates
## (single-threaded variant — see export_presets.cfg).
##
## Drag in the empty 3D area to orbit, mouse wheel to zoom.

# ------------------------------------------------------------------ params

const GROUP_ORDER: Array = ["Head shape", "Features", "Hair & beard", "Skin", "Expression & pose", "Scene"]
const SHAPE_PARAMS: Array = ["head_width", "head_height", "head_depth", "jaw_taper", "cheek_fullness", "forehead_height", "chin_protrusion", "eye_spacing"]

var params: Dictionary = {}
var toggles: Dictionary = {}
var param_defs: Array = []
var cap_style: int = 0

var slider_refs: Dictionary = {}
var value_labels: Dictionary = {}
var toggle_refs: Dictionary = {}

var rng := RandomNumberGenerator.new()
var time_accum: float = 0.0
var blink_timer: float = 2.6
var blink_t: float = 1.0
var blinking: bool = false
var blink_amt: float = 0.0
var look_x: float = 0.0
var look_y: float = 0.0
var look_smooth_x: float = 0.0
var look_smooth_y: float = 0.0
var needs_rebuild: bool = false

var cam_yaw: float = -0.32
var cam_pitch: float = 0.10
var cam_dist: float = 4.3
var dragging: bool = false

# ------------------------------------------------------------ node refs

var rig_root: Node3D
var head_root: Node3D
var head_mesh_inst: MeshInstance3D
var photo_rig: Node3D
var photo_on: bool = false
var hair_inst: MeshInstance3D
var sideburn_l: MeshInstance3D
var sideburn_r: MeshInstance3D
var cap_group: Node3D
var cap_inst: MeshInstance3D
var cap_band: MeshInstance3D
var ear_l: MeshInstance3D
var ear_r: MeshInstance3D
var brow_l: MeshInstance3D
var brow_r: MeshInstance3D
var eye_root_l: Node3D
var eye_root_r: Node3D
var eye_white_l: MeshInstance3D
var eye_white_r: MeshInstance3D
var iris_l: MeshInstance3D
var iris_r: MeshInstance3D
var pupil_l: MeshInstance3D
var pupil_r: MeshInstance3D
var nose_bridge: MeshInstance3D
var nose_tip: MeshInstance3D
var nose_base: MeshInstance3D
var nostril_l: MeshInstance3D
var nostril_r: MeshInstance3D
var wing_l: MeshInstance3D
var wing_r: MeshInstance3D
var mouth_cavity: MeshInstance3D
var teeth_inst: MeshInstance3D
var tongue_inst: MeshInstance3D
var upper_lip_l: MeshInstance3D
var upper_lip_r: MeshInstance3D
var lower_lip_l: MeshInstance3D
var lower_lip_r: MeshInstance3D
var corner_l: MeshInstance3D
var corner_r: MeshInstance3D
var beard_root: Node3D
var chin_beard: MeshInstance3D
var jaw_beard_l: MeshInstance3D
var jaw_beard_r: MeshInstance3D
var soul_patch: MeshInstance3D
var moustache_l: MeshInstance3D
var moustache_r: MeshInstance3D
var blush_l: MeshInstance3D
var blush_r: MeshInstance3D
var glasses_group: Node3D
var glasses_ring_l: MeshInstance3D
var glasses_ring_r: MeshInstance3D
var glasses_bridge: MeshInstance3D
var glasses_temple_l: MeshInstance3D
var glasses_temple_r: MeshInstance3D
var neck_inst: MeshInstance3D
var torso_inst: MeshInstance3D
var undershirt_inst: MeshInstance3D
var chain_inst: MeshInstance3D
var key_light: DirectionalLight3D
var camera: Camera3D

var panel: PanelContainer
var ref_rect: TextureRect
var status_label: Label
var preset_option: OptionButton
var cap_option: OptionButton

# ------------------------------------------------------------ materials

var skin_mat: StandardMaterial3D
var skin_shadow_mat: StandardMaterial3D
var hair_mat: StandardMaterial3D
var beard_mat: StandardMaterial3D
var brow_mat: StandardMaterial3D
var eye_white_mat: StandardMaterial3D
var iris_mat: StandardMaterial3D
var pupil_mat: StandardMaterial3D
var highlight_mat: StandardMaterial3D
var lip_mat: StandardMaterial3D
var mouth_dark_mat: StandardMaterial3D
var teeth_mat: StandardMaterial3D
var tongue_mat: StandardMaterial3D
var dark_mat: StandardMaterial3D
var cap_mat: StandardMaterial3D
var cap_band_mat: StandardMaterial3D
var scrubs_mat: StandardMaterial3D
var undershirt_mat: StandardMaterial3D
var glasses_mat: StandardMaterial3D
var chain_mat: StandardMaterial3D
var blush_mat: StandardMaterial3D
var floor_mat: StandardMaterial3D

var unit_sphere: SphereMesh
var unit_capsule: CapsuleMesh
var glasses_ring_mesh: TorusMesh
var chain_mesh: TorusMesh

# ------------------------------------------------------------------ setup

func _ready() -> void:
	rng.seed = 20261229
	params = _default_params()
	toggles = {"idle": true, "talk": false, "follow": false, "cap": false, "glasses": true, "reference": false, "photo": false}
	param_defs = _make_param_defs()
	_make_meshes()
	_make_materials()
	_build_scene_3d()
	_build_rig()
	_rebuild_head_mesh()
	_setup_photo_head()
	_build_ui()
	_sync_ui_from_params()
	_update_camera()
	set_process(true)


func _default_params() -> Dictionary:
	return {
		"head_width": 1.03, "head_height": 1.00, "head_depth": 0.98,
		"jaw_taper": 0.45, "cheek_fullness": 0.72, "forehead_height": 0.58,
		"chin_protrusion": 0.42, "neck_thickness": 1.00,
		"eye_size": 0.78, "eye_spacing": 0.50, "eye_opening": 0.85,
		"brow_thickness": 0.85, "brow_height": 0.45, "glasses_height": 0.55,
		"nose_size": 0.78, "nose_length": 0.62, "nose_width": 0.55,
		"ear_size": 0.55, "lip_fullness": 0.48,
		"beard_coverage": 0.82, "beard_grey": 0.88, "moustache_size": 0.68,
		"hair_grey": 0.42, "hairline_recede": 0.38, "hair_thickness": 0.72,
		"skin_tone": 0.42, "skin_ruddiness": 0.62,
		"smile": 0.38, "mouth_open": 0.06, "brow_raise": 0.18, "brow_furrow": 0.12,
		"head_yaw": -6.0, "head_pitch": 3.0, "head_roll": 0.0,
		"light_angle": 35.0, "camera_distance": 4.3,
	}


func _make_param_defs() -> Array:
	var defs: Array = []
	defs.append(_def("head_width", "Head width", 0.80, 1.20, 0.01, "Head shape"))
	defs.append(_def("head_height", "Head height", 0.85, 1.22, 0.01, "Head shape"))
	defs.append(_def("head_depth", "Head depth", 0.82, 1.18, 0.01, "Head shape"))
	defs.append(_def("jaw_taper", "Jaw taper", 0.0, 1.0, 0.01, "Head shape"))
	defs.append(_def("cheek_fullness", "Cheek fullness", 0.0, 1.0, 0.01, "Head shape"))
	defs.append(_def("forehead_height", "Forehead height", 0.0, 1.0, 0.01, "Head shape"))
	defs.append(_def("chin_protrusion", "Chin protrusion", 0.0, 1.0, 0.01, "Head shape"))
	defs.append(_def("neck_thickness", "Neck thickness", 0.6, 1.4, 0.01, "Head shape"))
	defs.append(_def("eye_size", "Eye size", 0.30, 1.30, 0.01, "Features"))
	defs.append(_def("eye_spacing", "Eye spacing", 0.30, 0.70, 0.01, "Features"))
	defs.append(_def("eye_opening", "Eyelid openness", 0.0, 1.0, 0.01, "Features"))
	defs.append(_def("brow_thickness", "Brow thickness", 0.10, 1.50, 0.01, "Features"))
	defs.append(_def("brow_height", "Brow height", 0.0, 1.0, 0.01, "Features"))
	defs.append(_def("glasses_height", "Glasses on head ↑", 0.0, 1.0, 0.01, "Features"))
	defs.append(_def("nose_size", "Nose size", 0.30, 1.40, 0.01, "Features"))
	defs.append(_def("nose_length", "Nose length", 0.0, 1.0, 0.01, "Features"))
	defs.append(_def("nose_width", "Nose width", 0.0, 1.0, 0.01, "Features"))
	defs.append(_def("ear_size", "Ear size", 0.0, 1.20, 0.01, "Features"))
	defs.append(_def("lip_fullness", "Lip fullness", 0.0, 1.0, 0.01, "Features"))
	defs.append(_def("beard_coverage", "Beard coverage", 0.0, 1.0, 0.01, "Hair & beard"))
	defs.append(_def("beard_grey", "Beard greyness", 0.0, 1.0, 0.01, "Hair & beard"))
	defs.append(_def("moustache_size", "Moustache size", 0.0, 1.0, 0.01, "Hair & beard"))
	defs.append(_def("hair_grey", "Hair greyness", 0.0, 1.0, 0.01, "Hair & beard"))
	defs.append(_def("hairline_recede", "Hairline recede", 0.0, 1.0, 0.01, "Hair & beard"))
	defs.append(_def("hair_thickness", "Hair thickness", 0.0, 1.0, 0.01, "Hair & beard"))
	defs.append(_def("skin_tone", "Skin tone", 0.0, 1.0, 0.01, "Skin"))
	defs.append(_def("skin_ruddiness", "Skin ruddiness", 0.0, 1.0, 0.01, "Skin"))
	defs.append(_def("smile", "Smile", 0.0, 1.0, 0.01, "Expression & pose"))
	defs.append(_def("mouth_open", "Mouth open", 0.0, 1.0, 0.01, "Expression & pose"))
	defs.append(_def("brow_raise", "Brow raise", 0.0, 1.0, 0.01, "Expression & pose"))
	defs.append(_def("brow_furrow", "Brow furrow", 0.0, 1.0, 0.01, "Expression & pose"))
	defs.append(_def("head_yaw", "Head yaw °", -60.0, 60.0, 0.5, "Expression & pose"))
	defs.append(_def("head_pitch", "Head pitch °", -35.0, 35.0, 0.5, "Expression & pose"))
	defs.append(_def("head_roll", "Head roll °", -25.0, 25.0, 0.5, "Expression & pose"))
	defs.append(_def("light_angle", "Key light angle °", -90.0, 90.0, 1.0, "Scene"))
	defs.append(_def("camera_distance", "Camera distance", 3.0, 7.0, 0.05, "Scene"))
	return defs


func _def(id: String, label: String, lo: float, hi: float, step: float, group: String) -> Dictionary:
	return {"id": id, "label": label, "min": lo, "max": hi, "step": step, "group": group}


func p(id: String) -> float:
	return float(params.get(id, 0.0))


func _hw() -> float:
	return p("head_width") * 0.92


func _hh() -> float:
	return p("head_height") * 1.05


func _hd() -> float:
	return p("head_depth") * 0.95


func _eye_x() -> float:
	return p("eye_spacing") * 0.62 * _hw()

# ------------------------------------------------------------------ meshes

func _make_meshes() -> void:
	unit_sphere = SphereMesh.new()
	unit_sphere.radius = 1.0
	unit_sphere.height = 2.0
	unit_sphere.radial_segments = 28
	unit_sphere.rings = 18
	unit_capsule = CapsuleMesh.new()
	unit_capsule.radius = 0.5
	unit_capsule.height = 2.0
	unit_capsule.radial_segments = 16
	glasses_ring_mesh = TorusMesh.new()
	glasses_ring_mesh.inner_radius = 0.105
	glasses_ring_mesh.outer_radius = 0.140
	glasses_ring_mesh.rings = 24
	glasses_ring_mesh.ring_segments = 10
	chain_mesh = TorusMesh.new()
	chain_mesh.inner_radius = 0.24
	chain_mesh.outer_radius = 0.275
	chain_mesh.rings = 28
	chain_mesh.ring_segments = 8


func _cylinder_mesh(r_top: float, r_bot: float, height: float) -> CylinderMesh:
	var m := CylinderMesh.new()
	m.top_radius = r_top
	m.bottom_radius = r_bot
	m.height = height
	m.radial_segments = 28
	return m


func _mi(parent: Node, mesh: Mesh, mat: Material) -> MeshInstance3D:
	var inst := MeshInstance3D.new()
	inst.mesh = mesh
	if mat != null:
		inst.material_override = mat
	parent.add_child(inst)
	return inst


func _salt_pepper_texture(seedv: int, dark: Color, light: Color, light_ratio: float) -> ImageTexture:
	var r := RandomNumberGenerator.new()
	r.seed = seedv
	var w := 128
	var h := 128
	var colvals: Array = []
	for x in range(w):
		colvals.append(r.randf())
	var img := Image.create(w, h, false, Image.FORMAT_RGB8)
	for x in range(w):
		for y in range(h):
			var streak: float = float(colvals[x])
			var n := r.randf()
			var t := clampf(streak * 0.45 + n * 0.65 - 0.15 + (light_ratio - 0.5) * 0.8, 0.0, 1.0)
			var c := dark.lerp(light, t)
			var j := r.randf_range(-0.05, 0.05)
			img.set_pixel(x, y, Color(clampf(c.r + j, 0.0, 1.0), clampf(c.g + j, 0.0, 1.0), clampf(c.b + j, 0.0, 1.0)))
	return ImageTexture.create_from_image(img)


func _cap_texture(style: int) -> ImageTexture:
	# 0 Batman black/yellow, 1 Batman comic panels, 2 Spider-Man, 3 Pirate, 4 Ghibli
	var palettes: Array = [
		[Color(0.05, 0.05, 0.07), Color(0.10, 0.10, 0.13), Color(0.16, 0.16, 0.20)],
		[Color(0.85, 0.80, 0.65), Color(0.20, 0.30, 0.65), Color(0.75, 0.20, 0.18), Color(0.95, 0.75, 0.20), Color(0.15, 0.15, 0.18), Color(0.90, 0.88, 0.82)],
		[Color(0.10, 0.45, 0.58), Color(0.12, 0.28, 0.55), Color(0.75, 0.15, 0.15), Color(0.95, 0.78, 0.18), Color(0.08, 0.55, 0.68)],
		[Color(0.62, 0.76, 0.85), Color(0.70, 0.82, 0.89), Color(0.55, 0.68, 0.80)],
		[Color(0.58, 0.72, 0.88), Color(0.66, 0.79, 0.92), Color(0.50, 0.64, 0.82)],
	]
	var palette: Array = palettes[style]
	var r := RandomNumberGenerator.new()
	r.seed = 77000 + style * 131
	var w := 128
	var h := 128
	var cell := 16
	var cells: Array = []
	for i in range(8 * 8):
		cells.append(palette[r.randi_range(0, palette.size() - 1)])
	var img := Image.create(w, h, false, Image.FORMAT_RGB8)
	for x in range(w):
		for y in range(h):
			var ci: int = int(x / cell) + int(y / cell) * 8
			var c: Color = cells[ci]
			var j := r.randf_range(-0.04, 0.04)
			c = Color(clampf(c.r + j, 0.0, 1.0), clampf(c.g + j, 0.0, 1.0), clampf(c.b + j, 0.0, 1.0))
			if style == 0:
				var s := r.randf()
				if s < 0.045:
					c = Color(0.98, 0.78, 0.15)
				elif s < 0.075:
					c = Color(0.85, 0.85, 0.82)
			elif style == 2 and r.randf() < 0.035:
				c = Color(0.80, 0.12, 0.12)
			elif style >= 3 and r.randf() < 0.055:
				c = Color(0.16, 0.24, 0.38)
			img.set_pixel(x, y, c)
	return ImageTexture.create_from_image(img)


func _std(color: Color, roughness: float, metallic: float = 0.0) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = color
	m.roughness = roughness
	m.metallic = metallic
	return m


func _make_materials() -> void:
	skin_mat = _std(Color(0.93, 0.74, 0.60), 0.62)
	skin_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	skin_shadow_mat = _std(Color(0.85, 0.66, 0.52), 0.7)
	hair_mat = _std(Color(1, 1, 1), 0.85)
	hair_mat.albedo_texture = _salt_pepper_texture(4101, Color(0.30, 0.22, 0.16), Color(0.86, 0.86, 0.84), 0.45)
	hair_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	beard_mat = _std(Color(1, 1, 1), 0.9)
	beard_mat.albedo_texture = _salt_pepper_texture(9202, Color(0.32, 0.25, 0.20), Color(0.94, 0.94, 0.92), 0.68)
	brow_mat = _std(Color(0.42, 0.36, 0.30), 0.85)
	eye_white_mat = _std(Color(0.96, 0.95, 0.93), 0.25)
	iris_mat = _std(Color(0.30, 0.42, 0.38), 0.3)
	pupil_mat = _std(Color(0.05, 0.05, 0.06), 0.25)
	highlight_mat = _std(Color(1, 1, 1), 0.1)
	highlight_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	lip_mat = _std(Color(0.64, 0.37, 0.31), 0.5)
	mouth_dark_mat = _std(Color(0.30, 0.10, 0.10), 0.6)
	teeth_mat = _std(Color(0.97, 0.95, 0.90), 0.35)
	tongue_mat = _std(Color(0.78, 0.42, 0.42), 0.55)
	dark_mat = _std(Color(0.16, 0.10, 0.09), 0.7)
	cap_mat = _std(Color(1, 1, 1), 0.8)
	cap_mat.albedo_texture = _cap_texture(cap_style)
	cap_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	cap_band_mat = _std(Color(0.08, 0.08, 0.10), 0.8)
	scrubs_mat = _std(Color(0.38, 0.54, 0.54), 0.85)
	undershirt_mat = _std(Color(0.92, 0.92, 0.90), 0.85)
	glasses_mat = _std(Color(0.06, 0.06, 0.07), 0.3, 0.4)
	chain_mat = _std(Color(0.85, 0.86, 0.88), 0.25, 0.9)
	blush_mat = _std(Color(0.88, 0.45, 0.38, 0.35), 1.0)
	blush_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	blush_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	floor_mat = _std(Color(0.13, 0.16, 0.20), 0.95)


func _apply_material_tints() -> void:
	var tone := p("skin_tone")
	var skin := Color(0.99, 0.82, 0.69).lerp(Color(0.74, 0.52, 0.38), tone)
	skin = skin.lerp(Color(0.93, 0.56, 0.46), p("skin_ruddiness") * 0.16)
	skin_mat.albedo_color = skin
	skin_shadow_mat.albedo_color = skin.darkened(0.12)
	var hg := p("hair_grey")
	hair_mat.albedo_color = Color(0.92, 0.76, 0.60).lerp(Color(1.05, 1.05, 1.05), hg)
	var bg := p("beard_grey")
	beard_mat.albedo_color = Color(0.78, 0.64, 0.52).lerp(Color(1.05, 1.05, 1.05), bg)
	brow_mat.albedo_color = Color(0.40, 0.33, 0.27).lerp(Color(0.75, 0.74, 0.72), hg * 0.55)
	var bc := blush_mat.albedo_color
	bc.a = p("skin_ruddiness") * 0.38
	blush_mat.albedo_color = bc

# ------------------------------------------------------------ scene build

func _build_scene_3d() -> void:
	var we := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.08, 0.10, 0.13)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.55, 0.58, 0.63)
	env.ambient_light_energy = 0.55
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	we.environment = env
	add_child(we)

	key_light = DirectionalLight3D.new()
	key_light.light_color = Color(1.0, 0.94, 0.85)
	key_light.light_energy = 1.15
	key_light.shadow_enabled = true
	add_child(key_light)

	var fill := OmniLight3D.new()
	fill.position = Vector3(-2.6, 1.1, 2.6)
	fill.light_color = Color(0.75, 0.85, 1.0)
	fill.light_energy = 0.45
	fill.omni_range = 9.0
	add_child(fill)

	var rim := OmniLight3D.new()
	rim.position = Vector3(0.4, 2.2, -2.6)
	rim.light_color = Color(0.9, 0.95, 1.0)
	rim.light_energy = 0.6
	rim.omni_range = 9.0
	add_child(rim)

	camera = Camera3D.new()
	camera.fov = 36.0
	camera.near = 0.05
	camera.far = 60.0
	add_child(camera)

	var floor_inst := _mi(self, _cylinder_mesh(3.2, 3.4, 0.08), floor_mat)
	floor_inst.position = Vector3(0, -2.36, 0)


func _build_rig() -> void:
	rig_root = Node3D.new()
	add_child(rig_root)
	head_root = Node3D.new()
	head_root.position = Vector3(0, 0.22, 0)
	rig_root.add_child(head_root)

	head_mesh_inst = _mi(head_root, null, skin_mat)
	hair_inst = _mi(head_root, unit_sphere, hair_mat)
	sideburn_l = _mi(head_root, unit_sphere, hair_mat)
	sideburn_r = _mi(head_root, unit_sphere, hair_mat)
	ear_l = _mi(head_root, unit_sphere, skin_shadow_mat)
	ear_r = _mi(head_root, unit_sphere, skin_shadow_mat)
	brow_l = _mi(head_root, unit_capsule, brow_mat)
	brow_r = _mi(head_root, unit_capsule, brow_mat)
	blush_l = _mi(head_root, unit_sphere, blush_mat)
	blush_r = _mi(head_root, unit_sphere, blush_mat)

	eye_root_l = Node3D.new()
	head_root.add_child(eye_root_l)
	eye_root_r = Node3D.new()
	head_root.add_child(eye_root_r)
	eye_white_l = _mi(eye_root_l, unit_sphere, eye_white_mat)
	eye_white_r = _mi(eye_root_r, unit_sphere, eye_white_mat)
	iris_l = _mi(eye_root_l, unit_sphere, iris_mat)
	iris_r = _mi(eye_root_r, unit_sphere, iris_mat)
	pupil_l = _mi(eye_root_l, unit_sphere, pupil_mat)
	pupil_r = _mi(eye_root_r, unit_sphere, pupil_mat)
	var hl1 := _mi(eye_root_l, unit_sphere, highlight_mat)
	var hl2 := _mi(eye_root_r, unit_sphere, highlight_mat)
	hl1.name = "highlight_l"
	hl2.name = "highlight_r"

	nose_bridge = _mi(head_root, unit_capsule, skin_mat)
	nose_tip = _mi(head_root, unit_sphere, skin_mat)
	nose_base = _mi(head_root, unit_sphere, skin_mat)
	wing_l = _mi(head_root, unit_sphere, skin_mat)
	wing_r = _mi(head_root, unit_sphere, skin_mat)
	nostril_l = _mi(head_root, unit_sphere, dark_mat)
	nostril_r = _mi(head_root, unit_sphere, dark_mat)

	mouth_cavity = _mi(head_root, unit_sphere, mouth_dark_mat)
	teeth_inst = _mi(head_root, unit_sphere, teeth_mat)
	tongue_inst = _mi(head_root, unit_sphere, tongue_mat)
	upper_lip_l = _mi(head_root, unit_capsule, lip_mat)
	upper_lip_r = _mi(head_root, unit_capsule, lip_mat)
	lower_lip_l = _mi(head_root, unit_capsule, lip_mat)
	lower_lip_r = _mi(head_root, unit_capsule, lip_mat)
	corner_l = _mi(head_root, unit_sphere, lip_mat)
	corner_r = _mi(head_root, unit_sphere, lip_mat)

	beard_root = Node3D.new()
	head_root.add_child(beard_root)
	chin_beard = _mi(beard_root, unit_sphere, beard_mat)
	jaw_beard_l = _mi(beard_root, unit_sphere, beard_mat)
	jaw_beard_r = _mi(beard_root, unit_sphere, beard_mat)
	soul_patch = _mi(beard_root, unit_sphere, beard_mat)
	moustache_l = _mi(beard_root, unit_capsule, beard_mat)
	moustache_r = _mi(beard_root, unit_capsule, beard_mat)

	cap_group = Node3D.new()
	head_root.add_child(cap_group)
	cap_inst = _mi(cap_group, unit_sphere, cap_mat)
	cap_band = _mi(cap_group, _cylinder_mesh(1.0, 1.0, 0.20), cap_band_mat)
	cap_group.visible = false

	glasses_group = Node3D.new()
	head_root.add_child(glasses_group)
	glasses_ring_l = _mi(glasses_group, glasses_ring_mesh, glasses_mat)
	glasses_ring_r = _mi(glasses_group, glasses_ring_mesh, glasses_mat)
	glasses_bridge = _mi(glasses_group, unit_capsule, glasses_mat)
	glasses_temple_l = _mi(glasses_group, unit_capsule, glasses_mat)
	glasses_temple_r = _mi(glasses_group, unit_capsule, glasses_mat)

	neck_inst = _mi(rig_root, _cylinder_mesh(0.30, 0.34, 0.55), skin_shadow_mat)
	torso_inst = _mi(rig_root, unit_sphere, scrubs_mat)
	undershirt_inst = _mi(rig_root, unit_sphere, undershirt_mat)
	chain_inst = _mi(rig_root, chain_mesh, chain_mat)


func _node3d_child(parent: Node, inst_name: String) -> Node3D:
	return parent.get_node(inst_name) as Node3D

# ------------------------------------------------------------ head mesh

func _deform(point: Vector3) -> Vector3:
	var ny := point.y
	var x := point.x * _hw()
	var y := point.y * _hh()
	var z := point.z * _hd()
	# jaw taper below the cheek line, then chin narrowing
	var jaw_t := smoothstep(0.05, 0.85, -ny)
	x *= 1.0 - p("jaw_taper") * 0.30 * jaw_t
	var chin_t := smoothstep(0.55, 1.0, -ny)
	x *= 1.0 - chin_t * 0.18
	# full cheeks
	var cheek_band := exp(-pow((ny + 0.22) / 0.30, 2.0))
	var cheek := p("cheek_fullness")
	var side_sign := 1.0 if point.x >= 0.0 else -1.0
	x += side_sign * cheek_band * cheek * 0.10 * absf(point.x)
	z += cheek_band * cheek * 0.05 * maxf(point.z, 0.0)
	# forehead raises and pushes slightly forward
	var fh := p("forehead_height")
	var fore_t := smoothstep(0.25, 0.95, ny)
	y += fore_t * fh * 0.10
	z += fore_t * maxf(point.z, 0.0) * fh * 0.05
	# subtle brow ridge
	var brow_band := exp(-pow((ny - 0.16) / 0.10, 2.0))
	z += brow_band * maxf(point.z, 0.0) * 0.035
	# eye sockets indent slightly
	var sock := 0.0
	var eye_xn := p("eye_spacing") * 0.62
	for sx in [-1.0, 1.0]:
		var exn := float(sx) * eye_xn
		var d2 := pow((point.x - exn) / 0.16, 2.0) + pow((point.y - 0.10) / 0.13, 2.0)
		sock = maxf(sock, exp(-d2))
	z -= sock * 0.045 * maxf(point.z, 0.0)
	# chin protrusion (front-bottom-centre)
	var chin_band := exp(-pow((ny + 0.78) / 0.22, 2.0)) * exp(-pow(point.x / 0.45, 2.0))
	z += chin_band * maxf(point.z, 0.0) * p("chin_protrusion") * 0.10
	# flatten the back of the skull a touch
	if z < 0.0:
		z *= 0.94
	# taper into the neck at the very bottom
	var neck_t := smoothstep(0.88, 1.0, -ny)
	x *= 1.0 - neck_t * 0.45
	z *= 1.0 - neck_t * 0.35
	y += neck_t * 0.06
	return Vector3(x, y, z)


func _tri(st: SurfaceTool, a: Vector3, b: Vector3, c: Vector3, ua: Vector2, ub: Vector2, uc: Vector2) -> void:
	st.set_uv(ua)
	st.add_vertex(a)
	st.set_uv(ub)
	st.add_vertex(b)
	st.set_uv(uc)
	st.add_vertex(c)


func _collect_mesh_instances(n: Node, out: Array) -> void:
	for c in n.get_children():
		if c is MeshInstance3D:
			out.append(c)
		_collect_mesh_instances(c, out)


func _setup_photo_head() -> void:
	var obj_path := "res://assets/reconstructed/face.obj"
	if not ResourceLoader.exists(obj_path):
		return
	var ps = load(obj_path) as PackedScene
	if ps == null:
		return
	var inst = ps.instantiate()
	if inst == null:
		return
	var face_tex = load("res://assets/reconstructed/texture.jpg") as Texture2D
	var hair_tex = load("res://assets/reconstructed/hair_texture.png") as Texture2D
	var meshes: Array = []
	_collect_mesh_instances(inst, meshes)
	if meshes.is_empty():
		return
	var bounds := AABB()
	var first := true
	var surf_names: Array = []
	var matched := false
	for mi_v in meshes:
		var mi = mi_v as MeshInstance3D
		if mi.mesh == null:
			continue
		var b = mi.get_aabb()
		if first:
			bounds = b
			first = false
		else:
			bounds = bounds.merge(b)
		for si in range(mi.mesh.get_surface_count()):
			var nm = mi.mesh.surface_get_name(si).to_lowercase()
			surf_names.append(nm)
			if nm.contains("face") or nm.contains("hair"):
				matched = true
	var skin_mat := StandardMaterial3D.new()
	skin_mat.albedo_color = Color(0.85, 0.66, 0.53)
	skin_mat.roughness = 0.72
	var face_mat := StandardMaterial3D.new()
	if face_tex != null:
		face_mat.albedo_texture = face_tex
	face_mat.roughness = 0.68
	var hair_mat_p := StandardMaterial3D.new()
	if hair_tex != null:
		hair_mat_p.albedo_texture = hair_tex
	hair_mat_p.roughness = 0.92
	var eye_tex = load("res://assets/reconstructed/eyeball_texture.png") as Texture2D
	var eye_mat := StandardMaterial3D.new()
	if eye_tex != null:
		eye_mat.albedo_texture = eye_tex
	eye_mat.roughness = 0.28
	var gi := 0
	for mi_v in meshes:
		var mi = mi_v as MeshInstance3D
		if mi.mesh == null:
			continue
		for si in range(mi.mesh.get_surface_count()):
			var m: StandardMaterial3D
			if matched:
				var nm = str(surf_names[gi])
				if nm.contains("face"):
					m = face_mat
				elif nm.contains("hair"):
					m = hair_mat_p
				elif nm.contains("eye"):
					m = eye_mat
				else:
					m = skin_mat
			else:
				if gi == 0:
					m = face_mat
				elif gi == 1:
					m = hair_mat_p
				else:
					m = skin_mat
			mi.set_surface_override_material(si, m)
			gi += 1
	photo_rig = Node3D.new()
	photo_rig.name = "PhotoHead"
	var s = 1.85 / maxf(bounds.size.y, 0.001)
	inst.scale = Vector3.ONE * s
	inst.position = -bounds.get_center() * s
	photo_rig.add_child(inst)
	head_root.add_child(photo_rig)
	toggles["photo"] = true
	_sync_photo_scale()
	_set_photo_mode(true)


func _set_photo_mode(on: bool) -> void:
	photo_on = on
	if photo_rig == null:
		return
	photo_rig.visible = on
	for child in head_root.get_children():
		if child != photo_rig:
			(child as Node3D).visible = not on


func _sync_photo_scale() -> void:
	if photo_rig == null:
		return
	photo_rig.scale = Vector3(
		p("head_width") / 1.03,
		p("head_height") / 1.00,
		p("head_depth") / 0.98)


func _rebuild_head_mesh() -> void:
	if head_mesh_inst == null:
		return
	var lat := 40
	var lon := 52
	var grid: Array = []
	for i in range(lat + 1):
		var theta := PI * float(i) / float(lat)
		var row: Array = []
		for j in range(lon + 1):
			var phi := PI + TAU * float(j) / float(lon)
			var pt := Vector3(sin(theta) * sin(phi), cos(theta), sin(theta) * cos(phi))
			row.append(_deform(pt))
		grid.append(row)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in range(lat):
		for j in range(lon):
			var a: Vector3 = grid[i][j]
			var b: Vector3 = grid[i][j + 1]
			var c: Vector3 = grid[i + 1][j]
			var d: Vector3 = grid[i + 1][j + 1]
			var uva := Vector2(float(j) / float(lon), float(i) / float(lat))
			var uvb := Vector2(float(j + 1) / float(lon), float(i) / float(lat))
			var uvc := Vector2(float(j) / float(lon), float(i + 1) / float(lat))
			var uvd := Vector2(float(j + 1) / float(lon), float(i + 1) / float(lat))
			_tri(st, a, c, b, uva, uvc, uvb)
			_tri(st, b, c, d, uvb, uvc, uvd)
	st.generate_normals()
	head_mesh_inst.mesh = st.commit()
	if photo_rig != null:
		_set_photo_mode(bool(toggles.get("photo", false)))
		_sync_photo_scale()

# ------------------------------------------------------------ layout

func _surface_z(x: float, y: float) -> float:
	var v := 1.0 - pow(x / _hw(), 2.0) - pow(y / _hh(), 2.0)
	return _hd() * sqrt(maxf(v, 0.0))


func _dir_angle(dir: Vector2) -> float:
	return atan2(dir.y, dir.x) - PI * 0.5


func _place_capsule(inst: MeshInstance3D, center: Vector3, dir: Vector2, length: float, thick: float) -> void:
	inst.position = center
	inst.rotation = Vector3(0, 0, _dir_angle(dir))
	inst.scale = Vector3(thick, length * 0.5, thick)


func _layout(eff_mouth: float, smile_eff: float) -> void:
	var hw := _hw()
	var hh := _hh()
	var hd := _hd()
	var ex := _eye_x()
	var eye_y := 0.10 * hh
	_apply_material_tints()

	# ears
	var ear_s := 0.55 + p("ear_size") * 0.75
	ear_l.position = Vector3(-hw * 0.985, eye_y - 0.10 * hh, 0)
	ear_r.position = Vector3(hw * 0.985, eye_y - 0.10 * hh, 0)
	ear_l.scale = Vector3(0.075, 0.155, 0.115) * ear_s
	ear_r.scale = Vector3(0.075, 0.155, 0.115) * ear_s
	ear_l.rotation = Vector3(0, 0, 0.18)
	ear_r.rotation = Vector3(0, 0, -0.18)

	# eyes (smile squint + blink shrink the opening)
	var open_factor := clampf(p("eye_opening") * (1.0 - blink_amt) * (1.0 - smile_eff * 0.16), 0.04, 1.15)
	var eye_s := p("eye_size")
	for side in [-1.0, 1.0]:
		var s := float(side)
		var root: Node3D = eye_root_l if s < 0.0 else eye_root_r
		var white: MeshInstance3D = eye_white_l if s < 0.0 else eye_white_r
		var iris: MeshInstance3D = iris_l if s < 0.0 else iris_r
		var pupil: MeshInstance3D = pupil_l if s < 0.0 else pupil_r
		var hl := root.get_node("highlight_l" if s < 0.0 else "highlight_r") as MeshInstance3D
		root.position = Vector3(s * ex, eye_y, _surface_z(s * ex, eye_y) - 0.018)
		var ew := 0.205 * eye_s
		var eh := 0.205 * eye_s * 0.82 * open_factor
		white.scale = Vector3(ew, eh, 0.075)
		var look_off := Vector3(look_smooth_x * 0.030 * eye_s, look_smooth_y * 0.022 * eye_s, 0.052)
		iris.position = look_off
		iris.scale = Vector3(ew * 0.46, eh * 0.92, 0.040)
		pupil.position = look_off + Vector3(0, 0, 0.026)
		pupil.scale = Vector3(ew * 0.20, eh * 0.42, 0.030)
		hl.position = look_off + Vector3(0.020, 0.022, 0.058)
		hl.scale = Vector3(0.020, 0.020, 0.012) * eye_s

	# brows
	var brow_y := eye_y + 0.135 * hh + p("brow_height") * 0.075 + p("brow_raise") * 0.05 + blink_amt * 0.012
	var brow_len := 0.235 * (0.80 + p("brow_thickness") * 0.30)
	var brow_thick := 0.030 + p("brow_thickness") * 0.040
	for side in [-1.0, 1.0]:
		var s := float(side)
		var brow: MeshInstance3D = brow_l if s < 0.0 else brow_r
		var slope := p("brow_furrow") * 0.34 - p("brow_raise") * 0.10
		var dir := Vector2(s, slope).normalized()
		var center := Vector3(s * ex + dir.x * brow_len * 0.22, brow_y, _surface_z(s * ex, brow_y) + 0.012)
		_place_capsule(brow, center, dir, brow_len, brow_thick)

	# nose
	var nose_s := p("nose_size")
	var nose_len := p("nose_length")
	var nose_w := 0.65 + p("nose_width") * 0.7
	var tip_y := -0.26 * hh - nose_len * 0.07
	var tip_z := _surface_z(0.0, tip_y) + 0.055 + nose_len * 0.13 + nose_s * 0.03
	var bridge_len := 0.36 + nose_len * 0.10
	nose_bridge.position = Vector3(0, 0.06 * hh, _surface_z(0.0, 0.10) + 0.028 + nose_len * 0.05)
	nose_bridge.rotation = Vector3(-0.16 - nose_len * 0.08, 0, 0)
	nose_bridge.scale = Vector3(0.105 * nose_s * (0.8 + nose_w * 0.3), bridge_len * 0.5, 0.115 * nose_s)
	nose_tip.position = Vector3(0, tip_y, tip_z)
	nose_tip.scale = Vector3(0.128, 0.108, 0.128) * nose_s * Vector3(1.0, 1.0, 1.0)
	nose_base.position = Vector3(0, tip_y - 0.052, tip_z - 0.055)
	nose_base.scale = Vector3(0.185 * nose_w * nose_s, 0.085 * nose_s, 0.105 * nose_s)
	wing_l.position = Vector3(-0.145 * nose_w * nose_s, tip_y - 0.030, tip_z - 0.050)
	wing_r.position = Vector3(0.145 * nose_w * nose_s, tip_y - 0.030, tip_z - 0.050)
	wing_l.scale = Vector3(0.075, 0.085, 0.085) * nose_s
	wing_r.scale = Vector3(0.075, 0.085, 0.085) * nose_s
	nostril_l.position = Vector3(-0.068 * nose_w * nose_s, tip_y - 0.078, tip_z - 0.006)
	nostril_r.position = Vector3(0.068 * nose_w * nose_s, tip_y - 0.078, tip_z - 0.006)
	nostril_l.scale = Vector3(0.034, 0.022, 0.030) * nose_s
	nostril_r.scale = Vector3(0.034, 0.022, 0.030) * nose_s

	# mouth
	var mouth_y := -0.45 * hh
	var mouth_z := _surface_z(0.0, mouth_y)
	var corner_x := 0.195 * hw * (0.88 + smile_eff * 0.22)
	var lip_t := 0.030 + p("lip_fullness") * 0.030
	mouth_cavity.position = Vector3(0, mouth_y - eff_mouth * 0.012, mouth_z - 0.038)
	mouth_cavity.scale = Vector3(corner_x * 0.92, 0.018 + eff_mouth * 0.105, 0.045)
	teeth_inst.visible = eff_mouth > 0.10
	teeth_inst.position = Vector3(0, mouth_y + 0.012, mouth_z - 0.020)
	teeth_inst.scale = Vector3(corner_x * 0.78, 0.030 + eff_mouth * 0.045, 0.032)
	tongue_inst.visible = eff_mouth > 0.22
	tongue_inst.position = Vector3(0, mouth_y - 0.030 - eff_mouth * 0.045, mouth_z - 0.018)
	tongue_inst.scale = Vector3(corner_x * 0.62, 0.038, 0.034)
	corner_l.position = Vector3(-corner_x, mouth_y + smile_eff * 0.040, mouth_z - 0.010)
	corner_r.position = Vector3(corner_x, mouth_y + smile_eff * 0.040, mouth_z - 0.010)
	corner_l.scale = Vector3.ONE * lip_t
	corner_r.scale = Vector3.ONE * lip_t
	var up_dir_l := Vector2(-1.0, 0.06 + smile_eff * 0.38).normalized()
	var up_dir_r := Vector2(1.0, 0.06 + smile_eff * 0.38).normalized()
	var up_center := Vector3(0, mouth_y + 0.018 + smile_eff * 0.016, mouth_z + 0.004)
	_place_capsule(upper_lip_l, up_center + Vector3(up_dir_l.x * corner_x * 0.48, up_dir_l.y * corner_x * 0.48, 0), up_dir_l, corner_x * 1.02, lip_t)
	_place_capsule(upper_lip_r, up_center + Vector3(up_dir_r.x * corner_x * 0.48, up_dir_r.y * corner_x * 0.48, 0), up_dir_r, corner_x * 1.02, lip_t)
	var lo_dir_l := Vector2(-1.0, 0.02 + smile_eff * 0.16).normalized()
	var lo_dir_r := Vector2(1.0, 0.02 + smile_eff * 0.16).normalized()
	var lo_center := Vector3(0, mouth_y - 0.048 - eff_mouth * 0.038, mouth_z + 0.002)
	_place_capsule(lower_lip_l, lo_center + Vector3(lo_dir_l.x * corner_x * 0.44, lo_dir_l.y * corner_x * 0.44, 0), lo_dir_l, corner_x * 0.92, lip_t * 1.10)
	_place_capsule(lower_lip_r, lo_center + Vector3(lo_dir_r.x * corner_x * 0.44, lo_dir_r.y * corner_x * 0.44, 0), lo_dir_r, corner_x * 0.92, lip_t * 1.10)

	# beard + moustache (moves with the jaw when talking)
	beard_root.position = Vector3(0, -eff_mouth * 0.055, 0)
	beard_root.rotation = Vector3(eff_mouth * 0.10, 0, 0)
	var cov := p("beard_coverage")
	var cov_s := 0.30 + cov * 0.80
	beard_root.visible = cov > 0.02
	var chin_y := -0.78 * hh
	chin_beard.position = Vector3(0, chin_y, _surface_z(0.0, chin_y) * 0.85 + 0.02)
	chin_beard.scale = Vector3(0.335, 0.295, 0.170) * cov_s
	chin_beard.rotation = Vector3(0.28, 0, 0)
	var jaw_c := 0.55 + cov * 0.50
	jaw_beard_l.position = Vector3(-hw * 0.46, -0.60 * hh, _surface_z(-hw * 0.46, -0.60 * hh) * 0.82)
	jaw_beard_r.position = Vector3(hw * 0.46, -0.60 * hh, _surface_z(hw * 0.46, -0.60 * hh) * 0.82)
	jaw_beard_l.scale = Vector3(0.175, 0.290, 0.150) * jaw_c
	jaw_beard_r.scale = Vector3(0.175, 0.290, 0.150) * jaw_c
	jaw_beard_l.rotation = Vector3(0.15, 0, 0.30)
	jaw_beard_r.rotation = Vector3(0.15, 0, -0.30)
	soul_patch.position = Vector3(0, mouth_y - 0.115, _surface_z(0.0, mouth_y - 0.11) - 0.020)
	soul_patch.scale = Vector3(0.085, 0.070, 0.055) * cov_s
	var mo := p("moustache_size")
	moustache_l.visible = mo > 0.02 and cov > 0.02 or mo > 0.35
	moustache_r.visible = moustache_l.visible
	for side in [-1.0, 1.0]:
		var s := float(side)
		var mo_inst: MeshInstance3D = moustache_l if s < 0.0 else moustache_r
		var mdir := Vector2(s, -0.34 - mo * 0.16).normalized()
		var mlen := 0.175 * (0.45 + mo * 0.75)
		var mstart := Vector3(s * 0.028, mouth_y + 0.052, mouth_z + 0.006)
		_place_capsule(mo_inst, mstart + Vector3(mdir.x * mlen * 0.42, mdir.y * mlen * 0.42, 0), mdir, mlen, 0.036 * (0.55 + mo * 0.65))

	# ruddy cheek blush patches
	var blush_s := 0.55 + p("cheek_fullness") * 0.65
	blush_l.position = Vector3(-hw * 0.50, -0.20 * hh, _surface_z(-hw * 0.50, -0.20 * hh) * 0.97)
	blush_r.position = Vector3(hw * 0.50, -0.20 * hh, _surface_z(hw * 0.50, -0.20 * hh) * 0.97)
	blush_l.scale = Vector3(0.240, 0.185, 0.055) * blush_s
	blush_r.scale = Vector3(0.240, 0.185, 0.055) * blush_s
	blush_l.rotation = Vector3(0, -0.5, 0.15)
	blush_r.rotation = Vector3(0, 0.5, -0.15)

	# hair (a slightly larger shell offset up/back so the face pokes out)
	var hair_on := not bool(toggles.get("cap", false))
	hair_inst.visible = hair_on
	sideburn_l.visible = hair_on
	sideburn_r.visible = hair_on
	var thick := p("hair_thickness")
	var recede := p("hairline_recede")
	var hs := 1.045 + thick * 0.045
	hair_inst.position = Vector3(0, 0.20 * hh + recede * 0.20, -0.09 - recede * 0.09)
	hair_inst.scale = Vector3(hw * hs, hh * hs, hd * hs)
	sideburn_l.position = Vector3(-hw * 0.90, 0.14 * hh, hd * 0.34)
	sideburn_r.position = Vector3(hw * 0.90, 0.14 * hh, hd * 0.34)
	sideburn_l.scale = Vector3(0.065, 0.190, 0.080) * (0.5 + thick * 0.7)
	sideburn_r.scale = Vector3(0.065, 0.190, 0.080) * (0.5 + thick * 0.7)
	sideburn_l.rotation = Vector3(0, 0, 0.22)
	sideburn_r.rotation = Vector3(0, 0, -0.22)

	# surgical cap
	cap_group.visible = not hair_on
	if cap_group.visible:
		cap_inst.position = Vector3(0, 0.17 * hh, -0.07)
		cap_inst.scale = Vector3(hw * 1.10, hh * 1.10, hd * 1.10)
		cap_band.position = Vector3(0, 0.50 * hh, 0.015)
		cap_band.scale = Vector3(hw * 1.035, 1.0, hd * 1.05)
		cap_band.rotation = Vector3(0.10, 0, 0)

	# glasses perched up on the head
	glasses_group.visible = bool(toggles.get("glasses", true))
	if glasses_group.visible:
		var gy := 0.52 * hh + p("glasses_height") * 0.34
		var gz := _surface_z(ex, gy) + 0.12
		glasses_ring_l.position = Vector3(-ex, gy, gz)
		glasses_ring_r.position = Vector3(ex, gy, gz)
		glasses_ring_l.rotation = Vector3(PI * 0.5 - 0.55, 0, 0.06)
		glasses_ring_r.rotation = Vector3(PI * 0.5 - 0.55, 0, -0.06)
		glasses_bridge.position = Vector3(0, gy + 0.055, gz + 0.045)
		glasses_bridge.rotation = Vector3(0, 0, PI * 0.5)
		glasses_bridge.scale = Vector3(0.028, (ex * 2.0 - 0.20) * 0.5, 0.028)
		glasses_temple_l.position = Vector3(-ex - 0.15, gy + 0.12, gz - 0.18)
		glasses_temple_l.rotation = Vector3(-1.05, 0, 0.20)
		glasses_temple_l.scale = Vector3(0.026, 0.22, 0.026)
		glasses_temple_r.position = Vector3(ex + 0.15, gy + 0.12, gz - 0.18)
		glasses_temple_r.rotation = Vector3(-1.05, 0, -0.20)
		glasses_temple_r.scale = Vector3(0.026, 0.22, 0.026)

	# neck, scrubs torso, undershirt, chain
	var neck_r := 0.30 * p("neck_thickness")
	neck_inst.position = Vector3(0, -1.05, -0.02)
	neck_inst.scale = Vector3(neck_r / 0.30, 1.0, neck_r / 0.30)
	torso_inst.position = Vector3(0, -1.62, -0.05)
	torso_inst.scale = Vector3(1.38, 0.66, 0.56)
	undershirt_inst.position = Vector3(0, -1.36, 0.40)
	undershirt_inst.scale = Vector3(0.30, 0.26, 0.16)
	chain_inst.position = Vector3(0, -1.10, 0.08)
	chain_inst.rotation = Vector3(1.15, 0, 0)
	chain_inst.scale = Vector3(1.0, 1.0, 1.25)

	# key light follows its angle slider
	var la := deg_to_rad(p("light_angle"))
	key_light.position = Vector3(sin(la) * 4.0, 2.6, cos(la) * 4.0)
	key_light.look_at_from_position(key_light.position, Vector3(0, 0.1, 0), Vector3.UP)


func _update_camera() -> void:
	if camera == null:
		return
	var dist := p("camera_distance")
	var cp := cos(cam_pitch)
	var pos := Vector3(sin(cam_yaw) * cp * dist, sin(cam_pitch) * dist + 0.18, cos(cam_yaw) * cp * dist)
	camera.position = pos
	camera.look_at(Vector3(0, 0.02, 0), Vector3.UP)

# ------------------------------------------------------------ animation

func _process(delta: float) -> void:
	time_accum += delta
	var t := time_accum

	# blink cycle
	blink_timer -= delta
	if blink_timer <= 0.0 and not blinking:
		blinking = true
		blink_t = 0.0
		blink_timer = rng.randf_range(2.2, 5.0)
	if blinking:
		blink_t += delta / 0.22
		if blink_t >= 1.0:
			blinking = false
			blink_amt = 0.0
		else:
			blink_amt = sin(blink_t * PI)

	# follow-cursor look
	if bool(toggles.get("follow", false)):
		var vp := get_viewport().get_mouse_position()
		var sz := get_viewport().get_visible_rect().size
		if sz.x > 1.0 and sz.y > 1.0:
			look_x = clampf((vp.x / sz.x) * 2.0 - 1.0, -1.0, 1.0)
			look_y = clampf(1.0 - (vp.y / sz.y) * 2.0, -1.0, 1.0)
	look_smooth_x = lerpf(look_smooth_x, look_x, clampf(delta * 7.0, 0.0, 1.0))
	look_smooth_y = lerpf(look_smooth_y, look_y, clampf(delta * 7.0, 0.0, 1.0))

	# talking mouth wave
	var eff_mouth := p("mouth_open")
	if bool(toggles.get("talk", false)):
		var wave := 0.42 + 0.30 * sin(t * 10.5) + 0.22 * sin(t * 23.7 + 1.3) + 0.12 * sin(t * 4.1)
		eff_mouth = clampf(wave, 0.02, 1.0)
	var smile_eff := p("smile")
	if bool(toggles.get("talk", false)):
		smile_eff = clampf(p("smile") * 0.6, 0.0, 1.0)

	if needs_rebuild:
		_rebuild_head_mesh()
		needs_rebuild = false

	_layout(eff_mouth, smile_eff)
	if photo_rig != null and photo_on:
		for child in head_root.get_children():
			if child != photo_rig:
				(child as Node3D).visible = false

	# head pose: base sliders + idle sway + follow-cursor influence
	var yaw := deg_to_rad(p("head_yaw"))
	var pitch := deg_to_rad(p("head_pitch"))
	var roll := deg_to_rad(p("head_roll"))
	if bool(toggles.get("idle", true)):
		yaw += sin(t * 0.45) * 0.045 + sin(t * 0.23 + 1.7) * 0.03
		pitch += sin(t * 0.8 + 0.6) * 0.022
		roll += sin(t * 0.55 + 2.1) * 0.018
		rig_root.position.y = sin(t * 1.35) * 0.012
	else:
		rig_root.position.y = 0.0
	if bool(toggles.get("follow", false)):
		yaw += look_smooth_x * 0.16
		pitch -= look_smooth_y * 0.10
	if bool(toggles.get("talk", false)):
		pitch += sin(t * 10.5) * 0.012
	head_root.rotation = Vector3(pitch, yaw, roll)

	_update_camera()

# ------------------------------------------------------------ input / orbit

func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT:
			dragging = mb.pressed
		elif mb.button_index == MOUSE_BUTTON_WHEEL_UP and mb.pressed:
			_set_param("camera_distance", clampf(p("camera_distance") - 0.25, 3.0, 7.0))
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN and mb.pressed:
			_set_param("camera_distance", clampf(p("camera_distance") + 0.25, 3.0, 7.0))
	elif event is InputEventMouseMotion and dragging:
		var mm := event as InputEventMouseMotion
		cam_yaw -= mm.relative.x * 0.005
		cam_pitch = clampf(cam_pitch + mm.relative.y * 0.004, -0.9, 1.1)

# ------------------------------------------------------------------ UI

func _make_label(text: String, size: int, color: Color = Color(0.92, 0.94, 0.96)) -> Label:
	var l := Label.new()
	l.text = text
	l.add_theme_font_size_override("font_size", size)
	l.add_theme_color_override("font_color", color)
	return l


func _build_ui() -> void:
	var layer := CanvasLayer.new()
	add_child(layer)

	var root_box := HBoxContainer.new()
	root_box.set_anchors_preset(Control.PRESET_FULL_RECT)
	root_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	layer.add_child(root_box)

	var spacer := Control.new()
	spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	spacer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root_box.add_child(spacer)

	panel = PanelContainer.new()
	panel.custom_minimum_size = Vector2(336, 0)
	panel.size_flags_vertical = Control.SIZE_EXPAND_FILL
	var style := StyleBoxFlat.new()
	style.bg_color = Color(0.10, 0.13, 0.17, 0.96)
	style.border_color = Color(0.30, 0.42, 0.52, 1.0)
	style.set_border_width_all(1)
	style.set_corner_radius_all(10)
	style.content_margin_left = 12
	style.content_margin_right = 12
	style.content_margin_top = 10
	style.content_margin_bottom = 10
	panel.add_theme_stylebox_override("panel", style)
	root_box.add_child(panel)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 6)
	panel.add_child(vb)

	var title := _make_label("Face Rigger — head simulation", 19, Color(0.62, 0.84, 0.92))
	vb.add_child(title)
	var sub := _make_label("Parametric likeness from your reference photos. Drag the model to orbit • wheel to zoom.", 12, Color(0.72, 0.78, 0.84))
	sub.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	vb.add_child(sub)

	# preset picker
	var preset_row := HBoxContainer.new()
	preset_row.add_theme_constant_override("separation", 6)
	vb.add_child(preset_row)
	preset_option = OptionButton.new()
	preset_option.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for item_name in ["Reference likeness", "Clean-shaven younger", "Full grey beard", "Batman cap look", "Spider-Man cap look", "Talking head"]:
		preset_option.add_item(item_name)
	preset_row.add_child(preset_option)
	var apply_btn := Button.new()
	apply_btn.text = "Apply"
	apply_btn.pressed.connect(_apply_selected_preset)
	preset_row.add_child(apply_btn)

	# cap style
	var cap_row := HBoxContainer.new()
	cap_row.add_theme_constant_override("separation", 6)
	vb.add_child(cap_row)
	cap_row.add_child(_make_label("Cap style", 13))
	cap_option = OptionButton.new()
	cap_option.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for cap_name in ["Batman — black/yellow", "Batman — comic panels", "Spider-Man", "Pirate (light blue)", "Ghibli (light blue)"]:
		cap_option.add_item(cap_name)
	cap_option.item_selected.connect(_on_cap_style_selected)
	cap_row.add_child(cap_option)

	# toggles
	var toggle_defs: Array = [
		["idle", "Idle animation (sway / blink)"],
		["talk", "Talking animation"],
		["follow", "Follow cursor (eyes + head)"],
		["cap", "Surgical cap"],
		["glasses", "Glasses up on head"],
		["reference", "Show reference photo"],
		["photo", "Photo head (reconstructed mesh)"],
	]
	for td in toggle_defs:
		var cb := CheckBox.new()
		cb.text = str(td[1])
		cb.add_theme_font_size_override("font_size", 13)
		cb.button_pressed = bool(toggles.get(str(td[0]), false))
		cb.toggled.connect(_on_toggle_toggled.bind(str(td[0])))
		vb.add_child(cb)
		toggle_refs[str(td[0])] = cb

	# sliders (scrollable)
	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	vb.add_child(scroll)
	var sliders_box := VBoxContainer.new()
	sliders_box.add_theme_constant_override("separation", 3)
	sliders_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(sliders_box)

	for group_name in GROUP_ORDER:
		var header := _make_label(str(group_name), 14, Color(0.55, 0.78, 0.88))
		sliders_box.add_child(header)
		for def in param_defs:
			if str(def["group"]) != str(group_name):
				continue
			sliders_box.add_child(_make_slider_row(def))

	# save / load / reset
	var btn_row := HBoxContainer.new()
	btn_row.add_theme_constant_override("separation", 6)
	vb.add_child(btn_row)
	var reset_btn := Button.new()
	reset_btn.text = "Reset likeness"
	reset_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	reset_btn.pressed.connect(_reset_likeness)
	btn_row.add_child(reset_btn)
	var save_btn := Button.new()
	save_btn.text = "Save sliders"
	save_btn.pressed.connect(_save_preset)
	btn_row.add_child(save_btn)
	var load_btn := Button.new()
	load_btn.text = "Load"
	load_btn.pressed.connect(_load_preset)
	btn_row.add_child(load_btn)

	status_label = _make_label("", 12, Color(0.62, 0.85, 0.70))
	status_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	vb.add_child(status_label)

	# reference photo (hidden until toggled on)
	ref_rect = TextureRect.new()
	ref_rect.custom_minimum_size = Vector2(0, 170)
	ref_rect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	ref_rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	ref_rect.visible = false
	vb.add_child(ref_rect)
	var ref_path := "res://assets/reference/portrait_front.jpg"
	if ResourceLoader.exists(ref_path):
		ref_rect.texture = load(ref_path) as Texture2D

	var footer := _make_label("Godot 4.8 • Web export: tools/export_web.sh", 11, Color(0.55, 0.62, 0.70))
	vb.add_child(footer)

	# panel show/hide button (top-left, outside the panel)
	var toggle_panel_btn := Button.new()
	toggle_panel_btn.text = "☰ Sliders"
	toggle_panel_btn.position = Vector2(12, 12)
	toggle_panel_btn.size = Vector2(110, 34)
	toggle_panel_btn.pressed.connect(_on_panel_toggle_button)
	layer.add_child(toggle_panel_btn)


func _make_slider_row(def: Dictionary) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 6)
	var id := str(def["id"])
	var caption := _make_label(str(def["label"]), 12)
	caption.custom_minimum_size = Vector2(126, 0)
	row.add_child(caption)
	var slider := HSlider.new()
	slider.min_value = float(def["min"])
	slider.max_value = float(def["max"])
	slider.step = float(def["step"])
	slider.value = p(id)
	slider.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	slider.value_changed.connect(_on_slider_value_changed.bind(id))
	row.add_child(slider)
	slider_refs[id] = slider
	var val := _make_label(_format_value(p(id), float(def["step"])), 12, Color(0.80, 0.88, 0.94))
	val.custom_minimum_size = Vector2(40, 0)
	val.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	row.add_child(val)
	value_labels[id] = val
	return row


func _format_value(v: float, step: float) -> String:
	if step >= 1.0:
		return "%d" % int(round(v))
	return "%.2f" % v


func _set_status(msg: String) -> void:
	if status_label != null:
		status_label.text = msg


func _on_slider_value_changed(value: float, id: String) -> void:
	params[id] = value
	if value_labels.has(id):
		var step := 0.01
		for def in param_defs:
			if str(def["id"]) == id:
				step = float(def["step"])
		(value_labels[id] as Label).text = _format_value(value, step)
	if SHAPE_PARAMS.has(id):
		needs_rebuild = true


func _set_param(id: String, value: float) -> void:
	params[id] = value
	if slider_refs.has(id):
		(slider_refs[id] as HSlider).set_value_no_signal(value)
	if value_labels.has(id):
		var step := 0.01
		for def in param_defs:
			if str(def["id"]) == id:
				step = float(def["step"])
		(value_labels[id] as Label).text = _format_value(value, step)
	if SHAPE_PARAMS.has(id):
		needs_rebuild = true


func _on_toggle_toggled(pressed: bool, id: String) -> void:
	toggles[id] = pressed
	if id == "reference" and ref_rect != null:
		ref_rect.visible = pressed
	if id == "photo":
		_set_photo_mode(pressed)


func _on_cap_style_selected(index: int) -> void:
	cap_style = index
	cap_mat.albedo_texture = _cap_texture(cap_style)
	if cap_style == 0 or cap_style == 1:
		cap_band_mat.albedo_color = Color(0.08, 0.08, 0.10)
	elif cap_style == 2:
		cap_band_mat.albedo_color = Color(0.14, 0.30, 0.52)
	else:
		cap_band_mat.albedo_color = Color(0.55, 0.68, 0.80)


func _on_panel_toggle_button() -> void:
	if panel != null:
		panel.visible = not panel.visible


func _sync_ui_from_params() -> void:
	for def in param_defs:
		var id := str(def["id"])
		if slider_refs.has(id):
			(slider_refs[id] as HSlider).set_value_no_signal(p(id))
		if value_labels.has(id):
			(value_labels[id] as Label).text = _format_value(p(id), float(def["step"]))
	for key in toggle_refs.keys():
		(toggle_refs[key] as CheckBox).set_pressed_no_signal(bool(toggles.get(key, false)))
	if cap_option != null:
		cap_option.select(cap_style)
	needs_rebuild = true

# ------------------------------------------------------------ presets

func _apply_preset_overrides(overrides: Dictionary) -> void:
	for k in overrides.keys():
		params[str(k)] = overrides[str(k)]
	needs_rebuild = true


func _apply_selected_preset() -> void:
	var idx := preset_option.selected if preset_option != null else 0
	match idx:
		0:
			_reset_likeness()
			_set_status("Reference likeness applied (from your portraits).")
		1:
			_apply_preset_overrides({
				"beard_coverage": 0.0, "moustache_size": 0.0, "hair_grey": 0.15,
				"beard_grey": 0.30, "forehead_height": 0.40, "cheek_fullness": 0.50,
				"skin_ruddiness": 0.28, "jaw_taper": 0.38, "hairline_recede": 0.18,
				"smile": 0.30, "brow_thickness": 0.65,
			})
			_sync_ui_from_params()
			_set_status("Clean-shaven younger look applied.")
		2:
			_apply_preset_overrides({
				"beard_coverage": 1.0, "beard_grey": 1.0, "moustache_size": 1.0,
				"hair_grey": 0.72, "cheek_fullness": 0.78, "skin_ruddiness": 0.62,
			})
			_sync_ui_from_params()
			_set_status("Full grey beard applied.")
		3:
			toggles["cap"] = true
			_on_cap_style_selected(0)
			toggles["glasses"] = true
			_sync_ui_from_params()
			_set_status("Batman black/yellow cap + glasses up (as in your photos).")
		4:
			toggles["cap"] = true
			_on_cap_style_selected(2)
			toggles["glasses"] = true
			_sync_ui_from_params()
			_set_status("Spider-Man cap applied.")
		5:
			toggles["talk"] = true
			toggles["idle"] = true
			_apply_preset_overrides({"mouth_open": 0.22, "smile": 0.22})
			_sync_ui_from_params()
			_set_status("Talking head on — watch the jaw, lips and beard move.")


func _reset_likeness() -> void:
	params = _default_params()
	toggles = {"idle": true, "talk": false, "follow": false, "cap": false, "glasses": true, "reference": false, "photo": photo_rig != null}
	cap_style = 0
	_on_cap_style_selected(0)
	_sync_ui_from_params()
	if ref_rect != null:
		ref_rect.visible = false
	_set_status("Reset to reference likeness.")


func _save_preset() -> void:
	var cfg := ConfigFile.new()
	for k in params.keys():
		cfg.set_value("face", str(k), params[k])
	for k in toggles.keys():
		cfg.set_value("toggles", str(k), toggles[k])
	cfg.set_value("toggles", "cap_style", cap_style)
	var err := cfg.save("user://face_rig_preset.cfg")
	if err == OK:
		_set_status("Saved slider preset (user://face_rig_preset.cfg).")
	else:
		_set_status("Save failed (error %d)." % err)


func _load_preset() -> void:
	var cfg := ConfigFile.new()
	var err := cfg.load("user://face_rig_preset.cfg")
	if err != OK:
		_set_status("No saved preset found yet — move some sliders, then Save.")
		return
	for k in _default_params().keys():
		if cfg.has_section_key("face", str(k)):
			params[str(k)] = float(cfg.get_value("face", str(k), params[k]))
	for k in ["idle", "talk", "follow", "cap", "glasses", "reference", "photo"]:
		if cfg.has_section_key("toggles", k):
			toggles[k] = bool(cfg.get_value("toggles", k, toggles[k]))
	cap_style = int(cfg.get_value("toggles", "cap_style", 0))
	_on_cap_style_selected(cap_style)
	if ref_rect != null:
		ref_rect.visible = bool(toggles.get("reference", false))
	_sync_ui_from_params()
	_set_status("Loaded saved slider preset.")
