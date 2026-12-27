import hashlib
from pathlib import Path

app_name = "camera_archive_management"
app_title = "Camera Archive Management"
app_publisher = "Camera Archive Management"
app_description = (
	"Camera inventory, motion events, vehicle registers, and offline-capable geographic tools for Frappe."
)
app_email = "josuecano22222@gmail.com"
app_license = "mit"
# Deliberately no ``app_logo_url`` hook: Frappe v16.62.2
# ``navbar_settings.get_app_logo()`` returns the second ``app_logo_url`` entry when exactly
# two apps are installed, which would replace the whole site's desk/navbar logo with this
# app's icon. The apps-screen tile, sidebar header and change log all read the logo from
# ``add_to_apps_screen`` below instead.
app_home = "/desk/camera-archive-management"

# Frappe v16 (tested baseline v16.62.2) is the supported major version.
# Bench owns the actual framework checkout.
required_apps = ["siraj_research"]

add_to_apps_screen = [
	{
		"name": "camera_archive_management",
		"logo": "/assets/camera_archive_management/images/camera_archive_logo.svg",
		"title": "Camera Archive Management",
		"route": "/desk/camera-archive-management",
		"has_permission": "camera_archive_management.api.map.has_app_permission",
	}
]

# Role records are provisioned as app fixtures. System Manager is a built-in role.
fixtures = [
	{
		"dt": "Role",
		"filters": [
			[
				"name",
				"in",
				[
					"CAM Viewer",
					"CAM Operator",
					"CAM Analyst",
					"CAM Archive Manager",
					"CAM Geo Administrator",
				],
			]
		],
	},
	{
		"dt": "Dashboard Chart",
		"filters": [
			[
				"chart_name",
				"in",
				[
					"Camera Archive - Camera Status",
					"Camera Archive - Daily Movements",
					"Camera Archive - Movement Direction",
					"Camera Archive - Vehicles by Type",
					"Camera Archive - Cameras by Area",
				],
			]
		],
	},
]

# Keep map presentation styles global. Camera-owned maps load their bundled
# Leaflet without replacing Frappe's global runtime or its Draw plugin.


def _content_versioned_asset(relative: str) -> str:
	"""Return an asset URL carrying a content-hash cache-busting query.

	Frappe serves non-``.bundle.`` app JS/CSS as a plain URL with no version, so a
	browser would keep a stale copy after the file changes. Hashing the source
	file makes the URL change automatically whenever its content changes, with no
	manual version to maintain.
	"""
	digest = hashlib.sha256((Path(__file__).parent / "public" / relative).read_bytes()).hexdigest()[:12]
	return f"/assets/camera_archive_management/{relative}?v={digest}"


boot_session = ["camera_archive_management.utils.localization.boot_translations"]

app_include_js = [
	_content_versioned_asset("js/camera_i18n.js"),
	_content_versioned_asset("js/camera_natural_earth.js"),
	_content_versioned_asset("js/camera_fov.js"),
	_content_versioned_asset("js/camera_geo_tools.js"),
	_content_versioned_asset("js/camera_offline_maps.js"),
	_content_versioned_asset("js/camera_map_tools.js"),
	_content_versioned_asset("js/camera_workflows.js"),
	_content_versioned_asset("js/camera_onboarding_panel.js"),
]
app_include_css = [
	_content_versioned_asset("css/camera_archive.css"),
	_content_versioned_asset("css/camera_natural_earth.css"),
	_content_versioned_asset("css/camera_geo_tools.css"),
	_content_versioned_asset("css/camera_onboarding_panel.css"),
]

# Camera credentials are plain-text Data fields at permlevel 1. Normal Desk/REST/export
# paths enforce that field level, and the explicit map payload omits all credential values.

# PostgreSQL would accept "GATE 1" beside "Gate 1", which MariaDB refuses.
_unique_text_events = {
	"validate": "camera_archive_management.utils.database.refuse_same_text",
	"before_rename": "camera_archive_management.utils.database.refuse_same_name",
}

doc_events = {
	**dict.fromkeys(
		(
			"CAM City",
			"CAM Governorate",
			"CAM Street",
			"CAM Vehicle",
			"Camera Account",
			"Camera Category",
			"Camera Type",
			"Vehicle Type",
		),
		_unique_text_events,
	),
	"Camera": {
		"validate": _unique_text_events["validate"],
		"before_rename": [
			_unique_text_events["before_rename"],
			"camera_archive_management.utils.permissions.refuse_merge_if_held",
		],
		"after_insert": "camera_archive_management.utils.camera_attachments.on_camera_update",
		"on_update": "camera_archive_management.utils.camera_attachments.on_camera_update",
		"after_rename": "camera_archive_management.utils.camera_attachments.on_camera_rename",
		"on_trash": "camera_archive_management.utils.permissions.refuse_if_held",
		"after_delete": "camera_archive_management.utils.camera_attachments.cleanup_empty_camera_folders",
	},
	"Motion Event": {
		"validate": "camera_archive_management.utils.permissions.refuse_to_rewrite_if_held",
		"before_rename": "camera_archive_management.utils.permissions.refuse_merge_if_held",
		"before_cancel": "camera_archive_management.utils.permissions.refuse_if_held",
		"on_trash": "camera_archive_management.utils.permissions.refuse_if_held",
	},
	"File": {
		"before_validate": [
			"camera_archive_management.utils.permissions.refuse_to_detach_if_held",
			"camera_archive_management.utils.camera_attachments.prepare_camera_file",
		],
		"on_trash": [
			"camera_archive_management.utils.permissions.refuse_if_held",
			"camera_archive_management.utils.camera_attachments.handle_camera_file_trash",
		],
		"after_delete": "camera_archive_management.utils.camera_attachments.cleanup_empty_camera_folders",
	},
	"Geo Dataset": {
		**_unique_text_events,
	},
}

# Cameras record events at the same time, and each event takes the next number of one series.
# The chart helper also works when Siraj's global chart override wins the installed-app order.
before_request = [
	"camera_archive_management.utils.database.wait_for_the_next_number",
	"camera_archive_management.api.charts.install",
]

# Events follow their camera: who may not read a camera, may not read its events either.
permission_query_conditions = {
	"Motion Event": "camera_archive_management.utils.permissions.motion_event_query_conditions",
	"Camera Incident Case": "camera_archive_management.utils.permissions.case_query_conditions",
	"File": "camera_archive_management.utils.permissions.file_query_conditions",
}
has_permission = {
	"Motion Event": "camera_archive_management.utils.permissions.has_motion_event_permission",
	"Camera Incident Case": "camera_archive_management.utils.permissions.has_case_permission",
	"CAM Map View": "camera_archive_management.utils.permissions.has_map_view_permission",
}

# Frappe v16 cannot sort chart data on PostgreSQL. This cooperative override is a fallback;
# the before-request helper also covers sites where Siraj's override is selected instead.
override_whitelisted_methods = {
	"frappe.desk.doctype.dashboard_chart.dashboard_chart.get": "camera_archive_management.api.charts.get",
	"frappe.desk.doctype.form_tour.form_tour.update_user_status": "camera_archive_management.api.form_tour.update_user_status",
}

# Match both canonical and translated seeded type names without translating arbitrary records.
standard_queries = {
	"Camera Type": "camera_archive_management.api.reference.search_reference",
	"Vehicle Type": "camera_archive_management.api.reference.search_reference",
}

scheduler_events = {}

# Enforce the Siraj contract before patches or initial schema synchronization.
before_install = ["camera_archive_management.geo.siraj.ensure_minimum_version"]
before_migrate = ["camera_archive_management.geo.siraj.ensure_minimum_version"]

# A new site marks all patches as done without running them, and needs these keys as well.
after_install = [
	"camera_archive_management.patches.v1_0.ensure_unique_keys.execute",
	"camera_archive_management.setup.database.ensure_postgres_indexes",
]

# Install additive reference catalogs and repair app-owned dashboard widgets.
# Number Card JSON is imported explicitly because Frappe v16 (verified against
# v16.62.2 IMPORTABLE_DOCTYPES) does not discover Number Cards in third-party
# app module folders. Dashboard Charts remain fixtures; a post-migrate repair
# restores only any missing app-owned chart records needed by the workspace.
after_migrate = [
	"camera_archive_management.setup.database.ensure_postgres_indexes",
	"camera_archive_management.setup.seed.seed_core_reference_data",
	"camera_archive_management.setup.dashboard.sync_number_cards",
	"camera_archive_management.setup.dashboard.sync_dashboard_charts",
	"camera_archive_management.setup.dashboard.sync_workspace_charts",
	"camera_archive_management.setup.dashboard.repair_workspace_chart_blocks",
]

# Geographic network services and caches are configured exclusively in Siraj Research.
