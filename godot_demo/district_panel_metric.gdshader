shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx;

// Meter-space projection from False Bottom's Panel Sections v4 material.
uniform sampler2D albedo_map : source_color, filter_nearest_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_map : filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D orm_map : filter_linear_mipmap_anisotropic, repeat_enable;
uniform float tile_m : hint_range(0.1, 32.0) = 4.0;
uniform vec3 albedo_tint = vec3(1.0);
uniform float roughness_gain : hint_range(0.1, 2.0) = 1.0;
uniform float normal_gain : hint_range(0.0, 2.0) = 1.0;
uniform float metallic_override : hint_range(-1.0, 1.0) = -1.0;
varying vec3 world_position;
varying vec3 reference_normal;

void vertex() {
	world_position = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	reference_normal = normalize(MODEL_NORMAL_MATRIX * NORMAL);
}

void fragment() {
	vec3 n = normalize(cross(dFdx(world_position), dFdy(world_position)));
	if (dot(n, reference_normal) < 0.0) { n = -n; }
	vec3 t = cross(vec3(0.0, 1.0, 0.0), n);
	t = length(t) < 0.001 ? vec3(1.0, 0.0, 0.0) : normalize(t);
	vec3 b = normalize(cross(n, t));
	vec2 metres = vec2(dot(world_position, t), dot(world_position, b));
	vec2 metric_uv = vec2(metres.x, -metres.y) / max(tile_m, 0.001);
	vec3 orm = texture(orm_map, metric_uv).rgb;
	ALBEDO = texture(albedo_map, metric_uv).rgb * albedo_tint;
	ROUGHNESS = clamp(orm.g * roughness_gain, 0.0, 0.98);
	METALLIC = metallic_override < 0.0 ? orm.b : metallic_override;
	AO = mix(1.0, orm.r, 0.3);
	vec3 sampled = texture(normal_map, metric_uv).rgb * 2.0 - 1.0;
	vec3 world_normal = normalize(t * sampled.x * normal_gain + b * sampled.y * normal_gain + n * sampled.z);
	NORMAL = normalize((VIEW_MATRIX * vec4(world_normal, 0.0)).xyz);
}
