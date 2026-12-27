// A floating setup checklist that opens a guided tour from the step that needs one.
//
// Frappe v16 draws a Module Onboarding inside a workspace block: it scrolls away with the page and
// cannot be put aside while somebody works. This panel renders the same standard records — the
// Module Onboarding, its Onboarding Steps and the Form Tour attached to a step — in a card pinned
// to a corner, and starts that tour from the step. Nothing is stored outside the records, so the
// workspace block, this panel and the API always agree: completion is the server's reading of the
// work (`get_onboarding_steps` folds in `is_work_done()`), and ticking a step goes through Frappe's
// `update_onboarding_step`, which refuses a step whose work is not done.
//
// Any project reuses it by naming its own Module Onboarding and the routes it belongs on:
//
//	frappe.cam_onboarding.start({ onboarding: "Stock Setup", routes: ["stock"] });
//
// The panel is per-user in the browser only: collapsed, dismissed and hidden-for-a-day are a
// localStorage record, while progress belongs to the site, as Frappe's own onboarding does.
(function () {
	const __ = window.cam_translate || globalThis.__ || ((value) => value);
	const GET_STEPS = "frappe.desk.doctype.onboarding_step.onboarding_step.get_onboarding_steps";
	const UPDATE_STEP = "frappe.desk.desktop.update_onboarding_step";
	const HOUR = 60 * 60 * 1000;
	const CAMERA_ONBOARDING = "Camera Archive Management Setup";
	const CAMERA_ONBOARDING_TEXT = {
		title: new Set([CAMERA_ONBOARDING]),
		subtitle: new Set([
			"From reference data and camera registration to verified movements and coverage review",
		]),
		success_message: new Set([
			"Your Camera Archive workspace is ready. Keep the location, movement, and coverage checks in your operating routine.",
		]),
	};

	function onboarding_text(settings, field, value) {
		return settings.onboarding === CAMERA_ONBOARDING &&
			CAMERA_ONBOARDING_TEXT[field]?.has(value)
			? __(value)
			: value;
	}

	function action_label(settings, step) {
		const label = step.action_label;
		if (
			settings.onboarding === CAMERA_ONBOARDING &&
			step.name === "Review geographic settings" &&
			(label === "Open Geo Settings" || label === globalThis.__?.("Open Geo Settings"))
		) {
			return __("Open Geo Settings");
		}
		return label || step.title || LABELS.start();
	}

	const DEFAULTS = {
		// The Module Onboarding record to render. Required.
		onboarding: null,
		// Desk routes the panel belongs on, as `frappe.get_route_str()` writes them. Empty means
		// every desk route, which is what a single-module app usually wants.
		routes: [],
		// Where the browser keeps "collapsed", "closed" and "hidden until" for this user.
		storage_key: "cam-onboarding-panel",
		hidden_hours: 24,
	};

	const LABELS = {
		kicker: () => __("Getting started"),
		expand: () => __("Expand the checklist"),
		collapse: () => __("Collapse the checklist"),
		close: () => __("Close the checklist"),
		start: () => __("Start Step"),
		skip: () => __("Skip"),
		skip_all: () => __("Skip all"),
		hide: () => __("Hide for a day"),
		guide: () => __("Guide"),
		optional: () => __("Optional"),
		skipped: () => __("Skipped"),
		done: () => __("Done"),
		reopen: () => __("Show the setup checklist"),
		steps_done: (done, total) => __("{0} of {1} steps done", [done, total]),
		steps_done_skipped: (done, total, skipped) =>
			__("{0} of {1} steps done · {2} skipped", [done, total, skipped]),
		confirm_skip_all: () =>
			__("Skip every step that is still open? The work stays on the list."),
		done_step: (title) => __("Done: {0}", [title]),
		no_action: (title) =>
			__("Nothing in this panel opens {0}. Open it from the workspace.", [title]),
	};

	function cint(value) {
		return Number.parseInt(value || 0, 10) || 0;
	}

	function escape_html(value) {
		return String(value ?? "").replace(
			/[&<>"']/g,
			(char) =>
				({
					"&": "&amp;",
					"<": "&lt;",
					">": "&gt;",
					'"': "&quot;",
					"'": "&#39;",
				}[char])
		);
	}

	// The row shows one line; the whole paragraph is in the opened step.
	function one_line(description, limit = 150) {
		const text = String(description || "")
			.replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
			.replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
			.replace(/[*_`>#]/g, "")
			.replace(/\s+/g, " ")
			.trim();
		if (text.length <= limit) return text;
		const cut = text.slice(0, limit);
		const stop = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("; "));
		return `${(stop > 40 ? cut.slice(0, stop + 1) : cut).trim()}…`;
	}

	function read_route() {
		try {
			const route = frappe.get_route();
			return Array.isArray(route) && route.length ? route : null;
		} catch (error) {
			return null;
		}
	}

	function read_route_string(segments) {
		try {
			return frappe.get_route_str() || segments.join("/");
		} catch (error) {
			return segments.join("/");
		}
	}

	function slug(text) {
		if (frappe.router && frappe.router.slug) return frappe.router.slug(text);
		return String(text || "")
			.toLowerCase()
			.replace(/[^a-z0-9]+/g, "-")
			.replace(/(^-|-$)/g, "");
	}

	function icon(name, stroke) {
		if (!frappe.utils || !frappe.utils.icon) return "";
		return frappe.utils.icon(name, "sm", "", stroke ? `--icon-stroke: ${stroke}` : "");
	}

	class OnboardingPanel {
		constructor(settings) {
			this.settings = Object.assign({}, DEFAULTS, settings || {});
			if (!this.settings.onboarding) {
				throw new Error("cam_onboarding: settings.onboarding names the Module Onboarding");
			}
			this.storage_key = [
				this.settings.storage_key,
				this.settings.onboarding,
				frappe.session.user,
			].join(":");
			this.state = this.read_state();
			this.steps = [];
			this.onboarding = null;
			this.loading = false;
			this.timer = null;
		}

		// --- lifetime -------------------------------------------------------------------------

		start() {
			if (!this.available()) return null;
			if (this.$el) return this;

			// Trimmed: newer jQuery reads a string that does not start with "<" as a selector.
			this.$el = $(this.template().trim());
			this.$el.attr("data-onboarding", this.settings.onboarding);
			$("body").append(this.$el);
			this.bind();

			frappe.router.on("change", () => this.on_route());
			// The first route can land after the desk says it is ready; the change event catches
			// that, and one retry covers a route that was set without an event.
			window.setTimeout(() => this.on_route(), 1000);
			// Work done in another tab finishes a step too; coming back re-reads the statuses.
			$(window).on("focus", () => this.refresh());

			this.on_route();
			return this;
		}

		destroy() {
			this.$el?.remove();
			this.$el = null;
		}

		// The site-wide switch is Frappe's own, and lives in the boot's system defaults; a site
		// that turns onboarding off gets no panel, and the rest of the desk is untouched.
		available() {
			if (!window.frappe || !frappe.boot || !frappe.session) return false;
			if (frappe.session.user === "Guest") return false;
			const defaults = frappe.boot.sysdefaults || {};
			if (!cint(defaults.enable_onboarding)) return false;
			if (frappe.boot.read_only) return false;
			return true;
		}

		on_route() {
			if (!this.$el) return;
			if (!this.on_route_here()) {
				this.$el.addClass("hidden");
				return;
			}
			this.refresh();
		}

		// The desk sets its route asynchronously, so `frappe.get_route()` is null at `app_ready` and
		// `frappe.get_route_str()` throws on it. Neither may escape from a widget: an exception in
		// an `app_ready` handler stops the handlers behind it and leaves the desk half built.
		on_route_here() {
			const routes = this.settings.routes || [];
			if (!routes.length) return true;
			const segments = read_route();
			if (!segments) return false;
			const names = this.route_names(segments, read_route_string(segments));
			return routes.some((name) => names.includes(name));
		}

		// The desk writes a workspace as `Workspaces/Camera Archive Management`, a page as its own
		// name, and a page below a workspace as `camera-archive-management/operations`: all three
		// are compared by the name a setting can name.
		route_names(segments, whole) {
			const names = [whole, segments[0]].filter(Boolean);
			if (segments[0] === "Workspaces" && segments[1]) {
				names.push(slug(segments[1]));
			}
			names.push(String(whole).split("/")[0]);
			return names;
		}

		// --- data -----------------------------------------------------------------------------

		async refresh() {
			if (this.loading) {
				this.pending = true;
				return;
			}
			this.loading = true;
			try {
				const onboarding = await frappe.model.with_doc(
					"Module Onboarding",
					this.settings.onboarding
				);
				if (!onboarding || !(onboarding.steps || []).length) {
					// A block that outlives the onboarding it names hides itself, not the desk.
					this.destroy();
					return;
				}
				this.onboarding = onboarding;
				if (!this.allowed_by_roles(onboarding)) {
					this.destroy();
					return;
				}
				this.steps = await frappe.xcall(GET_STEPS, { ob_steps: onboarding.steps });
				this.render();
			} catch (error) {
				// Someone outside the onboarding's roles is refused by the server: the panel is not
				// for them, and an error about a checklist would only confuse them.
				this.destroy();
			} finally {
				this.loading = false;
				if (this.pending && this.$el) {
					this.pending = false;
					this.refresh();
				}
			}
		}

		allowed_by_roles(onboarding) {
			const allowed = (onboarding.allow_roles || []).map((row) => row.role).filter(Boolean);
			if (!allowed.length) return true;
			const mine = (frappe.boot.user && frappe.boot.user.roles) || [];
			return allowed.some((role) => mine.includes(role));
		}

		next_step() {
			return this.steps.find((step) => !step.is_complete && !step.is_skipped) || null;
		}

		step_by_name(name) {
			return this.steps.find((step) => step.name === name) || null;
		}

		// --- state ----------------------------------------------------------------------------

		read_state() {
			try {
				return JSON.parse(window.localStorage.getItem(this.storage_key) || "{}") || {};
			} catch (error) {
				return {};
			}
		}

		save_state() {
			try {
				window.localStorage.setItem(this.storage_key, JSON.stringify(this.state));
			} catch (error) {
				// A browser with localStorage turned off keeps the panel usable for this page.
			}
		}

		// Hidden until a moment in the future: the card stays away, not the onboarding.
		is_hidden() {
			return Boolean(this.state.hidden_until) && Date.now() < this.state.hidden_until;
		}

		// --- rendering ------------------------------------------------------------------------

		template() {
			return `<aside class="cam-onboarding" role="complementary" aria-live="polite">
				<button type="button" class="cam-onboarding-pill">
					${icon("list-checks", "var(--ink-gray-7)")}
					<span class="cam-onboarding-pill-text"></span>
				</button>
				<div class="cam-onboarding-card">
					<div class="cam-onboarding-head">
						<span class="cam-onboarding-kicker"></span>
						<span class="cam-onboarding-head-actions">
							<button type="button" class="cam-onboarding-collapse"></button>
							<button type="button" class="cam-onboarding-close"></button>
						</span>
					</div>
					<div class="cam-onboarding-scroll">
						<h2 class="cam-onboarding-title"></h2>
						<p class="cam-onboarding-intro"></p>
						<div class="cam-onboarding-progress">
							<span class="cam-onboarding-bar"><span class="cam-onboarding-bar-fill"></span></span>
							<span class="cam-onboarding-count"></span>
						</div>
						<div class="cam-onboarding-success hidden">
							<span class="cam-onboarding-success-text"></span>
							<button type="button" class="cam-onboarding-done btn btn-primary btn-sm"></button>
						</div>
						<div class="cam-onboarding-steps" role="list"></div>
					</div>
					<div class="cam-onboarding-foot">
						<button type="button" class="cam-onboarding-link cam-onboarding-skip-all"></button>
						<span class="cam-onboarding-foot-right">
							<a class="cam-onboarding-link cam-onboarding-docs hidden" target="_blank" rel="noopener"></a>
							<button type="button" class="cam-onboarding-link cam-onboarding-hide"></button>
						</span>
					</div>
				</div>
			</aside>`;
		}

		bind() {
			this.$el.on("click", ".cam-onboarding-collapse", () => {
				this.state.collapsed = !this.state.collapsed;
				this.save_state();
				this.render();
			});
			this.$el.on("click", ".cam-onboarding-close", () => this.close());
			this.$el.on("click", ".cam-onboarding-pill", () => {
				this.state.closed = false;
				this.state.collapsed = false;
				this.save_state();
				this.render();
			});
			this.$el.on("click", ".cam-onboarding-hide", () => {
				this.state.hidden_until = Date.now() + this.settings.hidden_hours * HOUR;
				this.save_state();
				this.render();
			});
			this.$el.on("click", ".cam-onboarding-skip-all", () => this.skip_all());
			this.$el.on("click", ".cam-onboarding-step-head", (event) => {
				const step = this.step_by_name(
					$(event.currentTarget).closest("[data-step]").attr("data-step")
				);
				if (!step) return;
				this.state.open_step = this.state.open_step === step.name ? null : step.name;
				this.save_state();
				this.render();
			});
			this.$el.on("click", ".cam-onboarding-start", (event) => {
				event.stopPropagation();
				const step = this.step_by_name($(event.currentTarget).attr("data-step"));
				if (step) this.run_action(step);
			});
			this.$el.on("click", ".cam-onboarding-skip", (event) => {
				event.stopPropagation();
				const step = this.step_by_name($(event.currentTarget).attr("data-step"));
				if (step) this.update_status(step, "is_skipped");
			});
			this.$el.on("click", ".cam-onboarding-done", () => this.close());
		}

		render() {
			if (!this.$el) return;
			// A route change can arrive while a refresh is in flight; whichever runs last must not
			// put the card back on a page it does not belong on.
			if (!this.on_route_here() || this.is_hidden()) {
				this.$el.addClass("hidden");
				return;
			}
			this.$el.removeClass("hidden");
			this.$el.toggleClass("is-collapsed", Boolean(this.state.collapsed));
			this.$el.toggleClass("is-closed", Boolean(this.state.closed));

			const total = this.steps.length;
			const completed = this.steps.filter((step) => step.is_complete).length;
			const skipped = this.steps.filter(
				(step) => !step.is_complete && step.is_skipped
			).length;
			const settled = completed + skipped;
			const percent = total ? Math.round((settled / total) * 100) : 0;
			const count = skipped
				? LABELS.steps_done_skipped(completed, total, skipped)
				: LABELS.steps_done(completed, total);

			this.$el.find(".cam-onboarding-kicker").text(this.kicker());
			this.$el
				.find(".cam-onboarding-collapse")
				.attr("aria-label", this.state.collapsed ? LABELS.expand() : LABELS.collapse())
				.attr("title", this.state.collapsed ? LABELS.expand() : LABELS.collapse())
				.html(this.state.collapsed ? icon("chevron-up") : icon("chevron-down"));
			this.$el
				.find(".cam-onboarding-close")
				.attr("aria-label", LABELS.close())
				.attr("title", LABELS.close())
				.html(icon("x"));
			this.$el
				.find(".cam-onboarding-title")
				.text(
					onboarding_text(
						this.settings,
						"title",
						this.onboarding.title || this.settings.onboarding
					)
				);
			this.$el
				.find(".cam-onboarding-intro")
				.text(onboarding_text(this.settings, "subtitle", this.onboarding.subtitle || ""));
			this.$el.find(".cam-onboarding-bar-fill").css("width", `${percent}%`);
			this.$el.find(".cam-onboarding-count").text(`${count} · ${percent}%`);
			this.$el.find(".cam-onboarding-steps").html(this.steps_html());
			// Nothing left to do: the onboarding's own closing line, once, and a way out. The
			// steps stay on screen, because a checklist is also the record of what was done.
			const finished = Boolean(total) && !this.next_step();
			this.$el.find(".cam-onboarding-success").toggleClass("hidden", !finished);
			if (finished) {
				this.$el
					.find(".cam-onboarding-success-text")
					.text(
						onboarding_text(
							this.settings,
							"success_message",
							this.onboarding.success_message
						) || __("You're all set.")
					);
				this.$el.find(".cam-onboarding-done").text(LABELS.done());
			}
			this.$el
				.find(".cam-onboarding-skip-all")
				.text(LABELS.skip_all())
				.toggleClass("hidden", !this.next_step());
			this.$el.find(".cam-onboarding-hide").text(LABELS.hide());

			const guide = this.onboarding.documentation_url;
			this.$el
				.find(".cam-onboarding-docs")
				.toggleClass("hidden", !guide)
				.attr("href", guide || "#")
				.text(LABELS.guide());

			this.$el
				.find(".cam-onboarding-pill-text")
				.text(
					`${onboarding_text(
						this.settings,
						"title",
						this.onboarding.title || this.settings.onboarding
					)} · ${completed}/${total}`
				);
			this.$el.find(".cam-onboarding-pill").attr("title", LABELS.reopen());
		}

		kicker() {
			return LABELS.kicker();
		}

		steps_html() {
			const next = this.next_step();
			const open = this.step_by_name(this.state.open_step) || next;
			return this.steps
				.map((step) => this.step_html(step, step === next, step === open))
				.join("");
		}

		step_html(step, is_next, is_open) {
			const settled = step.is_complete || step.is_skipped;
			const classes = ["cam-onboarding-step"];
			if (step.is_complete) classes.push("is-done");
			else if (step.is_skipped) classes.push("is-skipped");
			if (is_next) classes.push("is-next");
			if (is_open) classes.push("is-open");
			if (step.is_optional) classes.push("is-optional");

			const marker = step.is_complete
				? icon("circle-check", "var(--ink-green-7)")
				: step.is_skipped
				? icon("circle-dashed", "var(--ink-gray-4)")
				: is_next
				? icon("circle-dashed", "var(--ink-gray-8)")
				: icon("circle", "var(--ink-gray-4)");

			const badge = step.is_optional
				? `<span class="cam-onboarding-badge">${escape_html(LABELS.optional())}</span>`
				: "";
			const skipped_label = step.is_skipped
				? `<span class="cam-onboarding-note">${escape_html(LABELS.skipped())}</span>`
				: "";

			const actions = is_open
				? `<div class="cam-onboarding-step-actions">
						<button type="button" class="cam-onboarding-start btn btn-primary btn-sm" data-step="${escape_html(
							step.name
						)}">${escape_html(action_label(this.settings, step))}</button>
						${
							settled
								? ""
								: `<button type="button" class="cam-onboarding-skip btn btn-default btn-sm" data-step="${escape_html(
										step.name
								  )}">${escape_html(LABELS.skip())}</button>`
						}
					</div>`
				: "";

			const detail =
				is_open && step.description
					? `<div class="cam-onboarding-step-detail">${
							frappe.markdown
								? frappe.markdown(step.description)
								: escape_html(step.description)
					  }</div>`
					: "";

			return `<div class="${classes.join(" ")}" data-step="${escape_html(
				step.name
			)}" role="listitem"${is_next ? ' aria-current="step"' : ""}>
				<button type="button" class="cam-onboarding-step-head" aria-expanded="${
					is_open ? "true" : "false"
				}">
					<span class="cam-onboarding-step-icon">${marker}</span>
					<span class="cam-onboarding-step-main">
						<span class="cam-onboarding-step-title">${escape_html(
							step.title || step.name
						)}${badge}${skipped_label}</span>
						<span class="cam-onboarding-step-line">${escape_html(one_line(step.description))}</span>
					</span>
				</button>
				${detail}
				${actions}
			</div>`;
		}

		// --- actions --------------------------------------------------------------------------

		// The same actions Frappe's onboarding offers, so a step drawn in either place behaves the
		// same way: the form a step creates opens, and its tour starts on it.
		run_action(step) {
			if (step.route_options && step.action !== "View Docs") {
				try {
					frappe.route_options = JSON.parse(step.route_options);
				} catch (error) {
					frappe.route_options = null;
				}
			}

			if (step.action === "Create Entry" || step.action === "Show Form Tour") {
				return this.open_form(step);
			}
			if (step.action === "Update Settings") return this.open_settings(step);
			if (step.action === "View Report") return this.open_report(step);
			if (step.action === "Go to Page") return this.open_page(step);
			if (step.action === "View Docs") return this.open_docs(step);
			if (step.action === "Complete Onboarding") return this.open_module(step);

			frappe.show_alert({
				message: LABELS.no_action(step.title || step.name),
				indicator: "orange",
			});
			return undefined;
		}

		open_form(step) {
			if (step.is_complete) {
				frappe.set_route("List", step.reference_document);
				return;
			}

			const return_to = frappe.get_route();
			const hooks = {};
			if (step.form_tour && (step.show_form_tour || step.action === "Show Form Tour")) {
				hooks.after_load = (frm) =>
					this.start_tour(frm, step, () => this.complete(step, return_to));
			}
			if (step.is_submittable) {
				hooks.after_save = () =>
					frappe.show_alert({
						message: __("Submit it to finish this step."),
						indicator: "blue",
					});
				hooks.after_submit = () => this.complete(step, return_to);
			} else {
				hooks.after_save = () => this.complete(step, return_to);
			}
			this.set_route_hooks(step, hooks);

			// A saved record would open with somebody else's values; the step is about entering a
			// new one, and the tour explains that form.
			frappe.set_route("Form", step.reference_document, "new");
		}

		open_settings(step) {
			const return_to = frappe.get_route();
			this.set_route_hooks(step, {
				after_load: (frm) => {
					frm.scroll_to_field(step.field);
					frm.doc.__unsaved = true;
				},
				// The server reads the saved value; if it is not the one the step expects, the user
				// stays on the form with the reason instead of the step being ticked.
				after_save: () => this.complete(step, return_to),
			});
			frappe.set_route("Form", step.reference_document);
		}

		open_report(step) {
			const route = frappe.utils.generate_route({
				name: step.reference_report,
				type: "report",
				is_query_report: step.report_type !== "Report Builder",
				doctype: step.report_reference_doctype,
			});
			return this.complete(step).then(() => frappe.set_route(route));
		}

		open_page(step) {
			const path = step.path || "";
			return this.complete(step, null, { silent: true }).then(() => {
				// A path outside the desk is another app's page, a load rather than a route.
				if (path.startsWith("/") && !path.startsWith("/desk")) {
					window.location.href = path;
				} else {
					frappe.set_route(path);
				}
			});
		}

		open_docs(step) {
			window.open(step.path, "_blank", "noopener");
			return this.complete(step, null, { silent: true });
		}

		open_module(step) {
			const name = step.module_onboarding
				? frappe.db.get_value("Module Onboarding", step.module_onboarding, "module")
				: null;
			Promise.resolve(name).then((module) => {
				if (module && frappe.app?.sidebar?.open_module) {
					frappe.app.sidebar.open_module(module);
				} else if (module) {
					frappe.set_route("modules", frappe.router.slug(module));
				}
			});
			// The step is done when that module's own onboarding is, so this ticks nothing.
		}

		// A guided step: the form dims, its fields light up one at a time, and the tour's own Back,
		// Next and close sit next to the field. The card steps aside while the tour is on screen.
		start_tour(frm, step, on_finish) {
			if (!frm?.tour) return;
			this.$el?.addClass("is-busy");
			const finish = () => {
				this.$el?.removeClass("is-busy");
				on_finish();
			};
			frm.tour
				.init({ tour_name: step.form_tour, on_finish: finish })
				.then(() => {
					if (!frm.tour.tour || !(frm.tour.tour.steps || []).length) {
						// A tour with no steps would leave the card hidden and the form dimmed.
						finish();
						return;
					}
					frm.tour.start();
				})
				.catch(() => finish());
		}

		// Frappe's `frappe.route_hooks` is one global the next form to load, save or submit takes,
		// whatever its DocType. A hook for another DocType puts itself back and does nothing, so
		// saving an unrelated record neither ticks this step nor spends the hook.
		set_route_hooks(step, hooks) {
			frappe.route_hooks = {};
			for (const [event, callback] of Object.entries(hooks)) {
				const hook = (frm) => {
					if (frm?.doctype !== step.reference_document) {
						frappe.route_hooks[event] = hook;
						return;
					}
					callback(frm);
				};
				frappe.route_hooks[event] = hook;
			}
		}

		// --- status ---------------------------------------------------------------------------

		complete(step, return_to, options = {}) {
			return this.update_status(step, "is_complete", options).then(() => {
				if (return_to) frappe.set_route(return_to);
			});
		}

		update_status(step, field, options = {}) {
			// A step that is done has spent the hooks set up for it.
			frappe.route_hooks = {};
			return frappe
				.xcall(UPDATE_STEP, { name: step.name, field, value: 1 })
				.then(() => {
					step[field] = 1;
					// The step just settled is not the one to work on next: open whichever step
					// follows it, so its Start Step button is the one in front of the user.
					if (this.state.open_step === step.name) {
						this.state.open_step = this.next_step()?.name || null;
						this.save_state();
					}
					this.render();
					if (field === "is_complete" && !options.silent) {
						frappe.show_alert({
							message: LABELS.done_step(step.title || step.name),
							indicator: "green",
						});
					}
				})
				.catch((error) => {
					// The server refuses a step whose work is not done and says why; showing its
					// message is the whole point, so nothing is swallowed here.
					if (!error?.message) {
						frappe.show_alert({
							message: __("This step is not finished yet."),
							indicator: "red",
						});
					}
				});
		}

		skip_all() {
			const open = this.steps.filter((step) => !step.is_complete && !step.is_skipped);
			if (!open.length) return;
			frappe.confirm(LABELS.confirm_skip_all(), () => {
				// One at a time: the server updates the onboarding's completion on each write, and
				// parallel writes would race on that.
				open.reduce(
					(chain, step) =>
						chain.then(() =>
							frappe.xcall(UPDATE_STEP, {
								name: step.name,
								field: "is_skipped",
								value: 1,
							})
						),
					Promise.resolve()
				)
					.then(() => this.refresh())
					.catch(() => this.refresh());
			});
		}

		// --- dismissal ------------------------------------------------------------------------

		close() {
			// Dismissed for good (per user, per browser): the pill below stays as the way back.
			this.state.closed = true;
			this.state.collapsed = false;
			this.save_state();
			this.render();
		}

		hide_for_a_day() {
			this.state.hidden_until = Date.now() + this.settings.hidden_hours * HOUR;
			this.save_state();
			this.render();
		}
	}

	window.cam_onboarding = {
		OnboardingPanel,
		DEFAULTS,
		panel: null,
		start(settings) {
			this.panel = this.panel || new OnboardingPanel(settings);
			return this.panel.start();
		},
	};

	// The app's own instance. `frappe.cam_onboarding.start({...})` from another app replaces the
	// settings of a panel that has not started yet; a site that wants its checklist elsewhere
	// passes `routes`.
	$(document).on("app_ready", () => {
		try {
			window.cam_onboarding.start({
				onboarding: "Camera Archive Management Setup",
				routes: ["camera-archive-management"],
			});
		} catch (error) {
			// A checklist is a convenience: it may not take the desk down with it.
			console.warn("cam_onboarding:", error);
		}
	});
})();
