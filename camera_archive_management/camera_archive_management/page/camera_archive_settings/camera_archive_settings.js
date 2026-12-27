frappe.pages["camera-archive-settings"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Settings"),
		single_column: true,
	});
	const items = [
		["Camera Type", "Camera Type"],
		["Camera Category", "Camera Category"],
		["Vehicle Type", "Vehicle Type"],
		["CAM Export Log", "CAM Export Log"],
	];
	const grid = document.createElement("div");
	grid.className = "row g-3 cam-settings-grid";
	for (const [doctype, label] of items) {
		const column = document.createElement("div");
		column.className = "col-sm-6 col-lg-4";
		const button = document.createElement("button");
		button.type = "button";
		button.className = "btn btn-default btn-block text-left";
		button.textContent = __(label);
		button.addEventListener("click", () => frappe.set_route("List", doctype));
		column.appendChild(button);
		grid.appendChild(column);
	}
	page.main.get(0).appendChild(grid);
};
