// Camera-owned wording, scoped to this app when another installed app has the same source text.
(function () {
	"use strict";

	function translate(text, values, context) {
		const own = typeof frappe !== "undefined" && frappe.boot?.camera_archive_translations;
		if (typeof text === "string" && !context && own && Object.hasOwn(own, text)) {
			const translation = own[text];
			return values && typeof values === "object"
				? translation.replace(/\{([^{}]+)\}/g, (match, key) => values[key] ?? match)
				: translation;
		}
		return typeof __ === "function" ? __(text, values, context) : text;
	}

	window.cam_translate = translate;
})();
