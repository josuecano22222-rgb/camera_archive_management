frappe.pages["camera-reference-catalogs"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Reference Catalogs"),
		single_column: true,
	});
	const catalogs = [
		["Camera Account", "Camera Account"],
		["Camera Category", "Camera Category"],
		["Country", "Country"],
		["CAM Governorate", "CAM Governorate"],
		["CAM City", "CAM City"],
		["CAM Street", "CAM Street"],
		["Boundary Dataset", "Siraj Boundary Dataset"],
		["Admin Boundary", "Siraj Admin Boundary"],
		["Gazetteer Place", "Siraj Gazetteer Place"],
	];
	const grid = document.createElement("div");
	grid.className = "row g-3 cam-reference-catalog-grid";
	for (const [doctype, label] of catalogs) {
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
