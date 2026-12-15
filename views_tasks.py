
from __future__ import annotations

from collections.abc import Callable
from contextlib import nullcontext
from datetime import date
from html import escape as html_escape

from nicegui import app, ui

import appstate
import task_logic
from store import QropError
from ui_kit import confirm, notes_panel, notify_error, page_frame, require_db, serie_label
from views_plan import image_urls, open_series_dialog

STATUS_ICON = {task_logic.DONE: ("check_circle", "positive", "Faite — cliquer pour annuler"),
               task_logic.TODO: ("radio_button_unchecked", "grey-7", "À faire — cliquer pour marquer faite aujourd'hui"),
               task_logic.LATE: ("error", "negative", "En retard — cliquer pour marquer faite aujourd'hui")}


def fr_day(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return d.strftime("%d/%m/%Y")



def date_input(label: str, value, clearable: bool = False):
    """Champ date : saisie directe (AAAA-MM-JJ) + calendrier flottant (icône à droite)."""
    field = ui.input(label, value=value).props("outlined dense" + (" clearable" if clearable else ""))
    with field:
        with ui.menu().props("no-parent-event") as menu:
            with ui.date().props("first-day-of-week=1").bind_value(field):
                with ui.row().classes("justify-end"):
                    ui.button("OK", on_click=menu.close).props("flat")
    with field.add_slot("append"):
        ui.icon("edit_calendar").on("click", menu.open).classes("cursor-pointer")
    return field


def render() -> None:
    store = appstate.STORE
    with page_frame("taches"):
        if not require_db():
            return
        default_year, default_week = task_logic.iso_week()
        saved_list_position = app.storage.user.get("tasks_list_position", {})
        if not isinstance(saved_list_position, dict):
            saved_list_position = {}
        try:
            year = int(saved_list_position.get("year", default_year))
            week = int(saved_list_position.get("week", default_week))
            if not 1 <= year <= 9999:
                raise ValueError
            year, week = task_logic.clamp_week(year, week)
        except (TypeError, ValueError, OverflowError):
            year, week = default_year, default_week
        saved_tab = app.storage.user.get("tasks_tab", "liste")
        if saved_tab not in ("liste", "calendrier"):
            saved_tab = "liste"
        view = {"year": year, "week": week, "search": "", "done": True, "todo": True, "late": True,
                "sel": None, "open": set(), "shown": [], "tab": saved_tab}

        def act(fn, *args) -> bool:
            if not store.writable:
                ui.notify(store.status or "Écriture impossible.", type="warning")
                return False
            try:
                fn(*args)
            except QropError as e:
                notify_error(e)
                content.refresh()
                return False
            content.refresh()
            return True

        # ------------------------------------------------------------ liste
        @ui.refreshable
        def content() -> None:
            monday, sunday = task_logic.week_bounds(view["year"], view["week"])
            today = date.today()
            late_too = monday <= today.isoformat() <= sunday
            tasks = store.list_tasks(monday, sunday, include_late=late_too)
            shown = task_logic.filter_tasks(
                tasks, monday, sunday, show_done=view["done"], show_todo=view["todo"],
                show_late=view["late"], needle=view["search"], today=today)
            groups = task_logic.group_by_type(shown)
            shown = [t for _, items in groups for t in items]       # ordre d'affichage = ordre clavier
            view["shown"] = shown
            if view["sel"] not in {t["task_id"] for t in shown}:
                view["sel"] = None
            range_label.set_text(f"du {fr_day(monday)} au {fr_day(sunday)}")
            ui.label(f"{len(shown)} tâche(s)").classes("text-lg font-medium")
            if not shown:
                ui.label("Aucune tâche pour cette sélection.").classes("text-grey-7 p-4")
                return
            task_series = [series for task in shown for series in task["series"]]
            images = image_urls(task_series) if task_series else {}
            parcel_paths_by_planting, location_paths = parcel_data(shown)
            for head, items in groups:
                with ui.row().classes("items-center gap-2 w-full px-2 pt-3 border-b-2 border-green-8"):
                    ui.element("span").style(
                        f"width:12px;height:12px;border-radius:50%;flex:none;"
                        f"background:{head.get('color') or '#66bb6a'}")
                    ui.label(head["type"]).classes("text-lg font-bold text-green-9")
                    ui.badge(str(len(items)), color="green-8")
                for t in items:
                    row_for(t, images, parcel_paths_by_planting, location_paths)

        def row_for(t: dict, images: dict,
                    parcel_paths_by_planting: dict[int, list[str]],
                    location_paths: dict[int, str]) -> None:
            st = task_logic.status(t)
            icon, color, tip = STATUS_ICON[st]
            selected = view["sel"] == t["task_id"]
            series = task_logic.distinct_series(t)
            parcel_paths = task_parcels(t, parcel_paths_by_planting, location_paths)
            line = ui.row().classes("items-center w-full no-wrap px-2 py-1 border-b border-grey-3 gap-2")
            line.props(f'data-task-id={t["task_id"]}')
            if selected:
                line.classes("bg-green-1")
            with line:
                ui.button(icon=icon, on_click=lambda tid=t["task_id"], d=bool(t["completed_date"]):
                          act(toggle_done, tid, d)).props(f"flat round dense color={color}").tooltip(tip)
                ui.element("span").style(
                    f"width:10px;height:10px;border-radius:50%;flex:none;"
                    f"background:{t.get('color') or '#66bb6a'}")
                labels = t["target_labels"]
                expanded = len(labels) <= 1 or t["task_id"] in view["open"]
                shown_labels = labels if expanded else labels[:1]
                target_text = ", ".join(shown_labels)
                if not expanded and len(labels) > 1:
                    target_text += f" (+{len(labels) - 1})"
                how = t["method"] or ""
                details = " · ".join(x for x in (
                    how, t["description"], target_text or ("" if how else t["type"]),
                ) if x)
                with ui.row().classes(
                        "items-center gap-2 grow min-w-0 no-wrap cursor-pointer").on(
                            "click", lambda tid=t["task_id"]: open_dialog(tid)):
                    if series:
                        for item in series[:3]:
                            url = images.get((item.get("crop") or "",
                                              item.get("variety") or ""))
                            image_classes = "w-12 h-12 shrink-0 object-contain"
                            if url:
                                ui.image(url).classes(image_classes).tooltip(
                                    f"{item.get('crop') or ''} — {item.get('variety') or ''}")
                            else:
                                ui.icon("eco").classes(
                                    image_classes + " text-green-8").tooltip(
                                        f"{item.get('crop') or 'Légume'} — "
                                        f"{item.get('variety') or 'variété'}")
                        if len(series) > 3:
                            ui.label(f"+{len(series) - 3}").classes("text-xs text-grey-8")
                    else:
                        ui.icon("eco").classes(
                            "w-12 h-12 shrink-0 text-green-8").tooltip(
                                "Aucune variété associée à cette tâche")
                    ui.label(details or t["type"]).classes("font-medium grow min-w-0 truncate").tooltip(
                        " · ".join(x for x in (
                            how, t["description"], ", ".join(labels) or t["type"],
                        ) if x)
                    )
                if parcel_paths:
                    parcel_numbers = ", ".join(dict.fromkeys(
                        path.rsplit(" › ", 1)[-1] for path in parcel_paths))
                    ui.label(f"P. {parcel_numbers}").classes(
                        "text-xs text-grey-7 shrink-0 truncate max-w-40").tooltip(
                            "Parcelle(s) : " + " · ".join(parcel_paths))
                if len(t["target_labels"]) > 1:
                    ui.button(icon="unfold_less" if t["task_id"] in view["open"] else "unfold_more",
                              on_click=lambda tid=t["task_id"]: toggle_details(tid)).props(
                        "flat round dense size=sm").tooltip("Détails")
                when = t["completed_date"] or t["assigned_date"]
                ui.label(fr_day(when)).classes("text-xs text-grey-7 w-24 text-right")
                with ui.row().classes("gap-0 no-wrap opacity-60"):
                    ui.button(icon="event", on_click=lambda tid=t["task_id"]: ask_done_date(tid)).props(
                        "flat round dense size=sm").tooltip("Faite à une autre date…")
                    if not t["completed_date"]:
                        ui.button("−7", on_click=lambda tid=t["task_id"]: act(store.shift_task, tid, -7)
                                  ).props("flat dense size=sm no-caps").tooltip("Reporter d'une semaine avant")
                        ui.button("+7", on_click=lambda tid=t["task_id"]: act(store.shift_task, tid, 7)
                                  ).props("flat dense size=sm no-caps").tooltip("Reporter d'une semaine après")
                    ui.button(icon="delete", on_click=lambda tid=t["task_id"]: delete(tid)).props(
                        "flat round dense size=sm color=negative").tooltip("Supprimer")

        def toggle_details(tid: int) -> None:
            view["open"] ^= {tid}
            content.refresh()

        def toggle_done(tid: int, was_done: bool) -> None:
            store.set_task_done(tid, None if was_done else date.today().isoformat())

        def ask_done_date(tid: int) -> None:
            if not store.writable:
                ui.notify(store.status or "Écriture impossible.", type="warning")
                return
            with ui.dialog() as dlg, ui.card():
                ui.label("Date de réalisation").classes("text-lg font-medium")
                picker = ui.date(value=date.today().isoformat())
                with ui.row().classes("w-full justify-end"):
                    ui.button("Annuler", on_click=dlg.close).props("flat")
                    ui.button("Valider", on_click=lambda: (dlg.close(), act(
                        store.set_task_done, tid, picker.value))).props("color=primary")
            dlg.on("hide", dlg.delete)
            dlg.open()

        def delete(tid: int, on_deleted: Callable[[], None] | None = None) -> None:
            if not store.writable:
                ui.notify(store.status or "Écriture impossible.", type="warning")
                return
            task = store.get_task(tid)
            if task is None:
                content.refresh()
                return
            reason = task_logic.can_delete(task)
            if reason:
                ui.notify(reason, type="warning")
                return

            def remove() -> None:
                if act(store.delete_task, tid) and on_deleted:
                    on_deleted()

            confirm(f"Supprimer la tâche « {task['type']} » ?", remove)

        # ------------------------------------------------------------ en-tête
        def set_week(year: int, week: int) -> None:
            year, week = task_logic.clamp_week(year, week)
            if (year, week) == (view["year"], view["week"]):
                return
            view["year"], view["week"] = year, week
            app.storage.user["tasks_list_position"] = {"year": year, "week": week}
            year_in.set_value(year)
            week_in.set_value(week)
            content.refresh()

        def step(delta: int) -> None:
            y2, w2 = task_logic.shift_week(view["year"], view["week"], delta)
            set_week(y2, w2)

        def flag(key: str):
            def handler(e) -> None:
                view[key] = bool(e.value)
                content.refresh()
            return handler

        def refresh_views() -> None:
            content.refresh()
            calendar_view.refresh()

        ui.label("Calendrier des tâches").classes("text-2xl font-bold")
        list_box = ui.column().classes("w-full gap-2")
        cal_box = ui.column().classes("w-full gap-2")
        list_box.set_visibility(view["tab"] == "liste")
        cal_box.set_visibility(view["tab"] == "calendrier")

        # ------------------------------------------------------------ calendrier global
        saved_calendar = app.storage.user.get("tasks_calendar", {})
        if not isinstance(saved_calendar, dict):
            saved_calendar = {}
        saved_mode = saved_calendar.get("mode")
        mode = saved_mode if saved_mode in ("week", "month", "year") else "week"
        saved_show_done = saved_calendar.get("show_done", False)
        show_done = saved_show_done if isinstance(saved_show_done, bool) else False
        saved_anchor = saved_calendar.get("anchor")
        try:
            anchor = date.fromisoformat(saved_anchor).isoformat() if isinstance(
                saved_anchor, str) else date.today().isoformat()
        except ValueError:
            anchor = date.today().isoformat()
        cal = {"mode": mode, "anchor": anchor, "show_done": show_done}
        ui.add_css(".cal-drop { outline: 2px dashed #2e7d32; background: #e8f5e9 !important; }")
        ui.add_css("""
            #task-calendar-print { display: none; }
            .task-calendar-grid {
                display: grid;
                grid-template-columns: repeat(7, minmax(0, 1fr));
                gap: 1px;
            }
            .task-calendar-day {
                min-width: 0;
                border: 1px solid #aaa;
                padding: 1mm;
                overflow-wrap: anywhere;
            }
            .task-calendar-item { font-size: 6.5pt; line-height: 1.15; }
            .task-calendar-item img {
                width: 14px;
                height: 14px;
                object-fit: contain;
                vertical-align: middle;
            }
            .task-calendar-parcel { color: #555; font-size: 6pt; }
            @media print {
                @page { size: A4 landscape; margin: 8mm; }
                body * { visibility: hidden !important; }
                #task-calendar-print, #task-calendar-print * { visibility: visible !important; }
                #task-calendar-print {
                    display: block !important;
                    position: fixed !important;
                    inset: 0;
                    width: 100%;
                    background: white;
                }
            }
        """)

        def save_calendar_preferences() -> None:
            app.storage.user["tasks_calendar"] = {
                "mode": cal["mode"],
                "anchor": cal["anchor"],
                "show_done": cal["show_done"],
            }

        def move_to(e, day: str) -> None:
            """Dépôt d'une tâche sur un jour : e.args = identifiant de la tâche glissée."""
            try:
                tid = int(e.args)
            except (TypeError, ValueError):
                return
            if not store.writable:
                ui.notify(store.status or "Écriture impossible.", type="warning")
                return
            task = store.get_task(tid)
            if task is not None and task["assigned_date"][:10] == day:
                return                                                  # déposée sur son propre jour
            try:
                store.set_task_date(tid, day)
            except QropError as err:
                notify_error(err)
            else:
                ui.notify(f"Tâche déplacée au {fr_day(day)}", type="positive")
            refresh_views()

        def cal_go(mode: str | None = None, anchor: str | None = None, delta: int = 0) -> None:
            if mode:
                cal["mode"] = mode
                mode_tg.set_value(mode)
                month_pdf_button.set_visibility(cal["mode"] == "month")
            cal["anchor"] = (task_logic.shift_anchor(cal["mode"], anchor or cal["anchor"], delta)
                             if delta else (anchor or cal["anchor"]))
            save_calendar_preferences()
            calendar_view.refresh()

        def show_done_changed(event) -> None:
            cal["show_done"] = bool(event.value)
            save_calendar_preferences()
            calendar_view.refresh()

        def parcel_data(tasks: list[dict]) -> tuple[dict[int, list[str]], dict[int, str]]:
            if not tasks:
                return {}, {}
            location_paths = {
                int(location["location_id"]): location["path"]
                for location in store.list_locations()
            }
            planting_ids = {
                int(planting["planting_id"])
                for task in tasks for planting in task["series"]
            }
            parcel_paths_by_planting: dict[int, list[str]] = {}
            if planting_ids:
                for occupation in store.location_occupations():
                    planting_id = int(occupation["planting_id"])
                    location_path = location_paths.get(int(occupation["location_id"]))
                    if planting_id in planting_ids and location_path:
                        parcel_paths_by_planting.setdefault(planting_id, []).append(location_path)
            return parcel_paths_by_planting, location_paths

        def task_parcels(task: dict, parcel_paths_by_planting: dict[int, list[str]],
                         location_paths: dict[int, str]) -> list[str]:
            paths = [
                location_paths[int(location_id)]
                for location_id in task.get("location_ids", [])
                if int(location_id) in location_paths
            ]
            for planting in task.get("series") or []:
                paths.extend(parcel_paths_by_planting.get(int(planting["planting_id"]), []))
            return list(dict.fromkeys(paths))

        def entry(t: dict, images: dict, compact: bool,
                  parcel_paths_by_planting: dict[int, list[str]],
                  location_paths: dict[int, str]) -> None:
            icon, color = task_logic.icon_for(t["task_type_id"])
            late = task_logic.status(t) == task_logic.LATE
            done = bool(t.get("completed_date"))
            series = task_logic.distinct_series(t)
            how = t["method"] or ""
            names = ", ".join(dict.fromkeys(s["crop"] for s in series)) or ", ".join(t["target_labels"])
            parcel_paths = task_parcels(t, parcel_paths_by_planting, location_paths)
            tip = " — ".join(x for x in (t["type"], how) if x)
            tip += ("\n" + "\n".join(t["target_labels"]) if t["target_labels"] else "")
            if parcel_paths:
                tip += "\nParcelle(s) : " + ", ".join(parcel_paths)
            tip += ("\n" + t["description"] if t["description"] else "")
            tip += "\n(en retard)" if late else ""
            tip += f"\n(faite le {fr_day(t['completed_date'])})" if done else ""
            tip += "\n\nClic pour modifier · avec la souris, glisser sur un autre jour pour changer la date"
            status_outline = ("outline:2px solid #2e7d32;outline-offset:1px" if done else
                              "outline:3px solid #e53935" if late else "")
            box = ui.row().classes("items-center no-wrap gap-1 rounded cursor-pointer").style(
                f"border-left:3px solid {color};background:{color}1f;padding:2px 4px;max-width:100%"
                + (f";{status_outline}" if status_outline else "") + ";cursor:grab")
            box.props(
                f'data-task-id={t["task_id"]} draggable={"false" if done else "true"}'
            ).mark("task-cal-entry")
            box.on("click", lambda tid=t["task_id"]: open_dialog(tid))      # simple clic = ouvrir la boîte
            if not done:
                # Glisser-déposer réservé à la souris : au tactile le geste est annulé (le défilement
                # ne doit pas décaler les tâches).
                box.on("dragstart", js_handler=f"(e) => {{ if (!window.matchMedia('(pointer: fine)').matches) "
                                               f"{{ e.preventDefault(); return; }} "
                                               f"e.dataTransfer.setData('text/plain', '{t['task_id']}'); "
                                               "e.dataTransfer.effectAllowed = 'move'; }")
            with box:
                ui.icon(icon).style(f"color:{color};font-size:{16 if compact else 22}px;flex:none")
                limit = 1 if compact else 3
                for s in series[:limit]:
                    url = images.get((s.get("crop") or "", s.get("variety") or ""))
                    image_classes = ("w-5 h-5" if compact else "w-8 h-8") + \
                        " shrink-0 object-contain"
                    if url:
                        ui.image(url).classes(image_classes).tooltip(
                            f"{s.get('crop') or ''} — {s.get('variety') or ''}")
                    else:
                        ui.icon("eco").classes(image_classes + " text-green-8").tooltip(
                            f"{s.get('crop') or 'Légume'} — {s.get('variety') or 'variété'}")
                if len(series) > limit:
                    ui.label(f"+{len(series) - limit}").classes("text-xs text-grey-8")
                if not compact:
                    ui.label(names or t["type"]).classes("text-xs min-w-0 truncate")
                if parcel_paths:
                    parcel_numbers = ", ".join(dict.fromkeys(
                        path.rsplit(" › ", 1)[-1] for path in parcel_paths))
                    ui.label(f"P. {parcel_numbers}").classes(
                        "text-xs text-grey-8 truncate min-w-0")
            box.tooltip(tip)

        @ui.refreshable
        def month_print_view() -> None:
            anchor_date = date.fromisoformat(cal["anchor"])
            year, month_number = anchor_date.year, anchor_date.month
            start, end = task_logic.calendar_range("month", cal["anchor"])
            tasks = store.list_tasks(start, end)
            by_day = task_logic.planned_by_day(
                tasks, start, end, include_done=cal["show_done"])
            task_series = [series for task in tasks for series in task["series"]]
            images = image_urls(task_series) if task_series else {}
            parcel_paths_by_planting, location_paths = parcel_data(tasks)
            weeks = task_logic.month_weeks(cal["anchor"])
            parts = [
                '<div id="task-calendar-print">',
                f'<h2>{html_escape(task_logic.MONTHS_FR[month_number - 1].capitalize())} '
                f'{year}</h2>',
                f'<div class="task-calendar-grid" style="grid-template-rows:'
                f'7mm repeat({len(weeks)}, minmax(25mm, auto));">',
            ]
            parts.extend(
                f'<div class="task-calendar-day"><strong>{html_escape(day[:3].capitalize())}'
                '</strong></div>' for day in task_logic.WEEKDAYS_FR
            )
            for week in weeks:
                for day in week:
                    day_date = date.fromisoformat(day)
                    faded = ' style="color:#999;background:#f5f5f5"' \
                        if day_date.month != month_number else ""
                    parts.append(
                        f'<div class="task-calendar-day"{faded}>'
                        f'<strong>{day_date.day}</strong>'
                    )
                    for task in by_day.get(day, []):
                        if task.get("completed_date"):
                            marker = "✓"
                        elif task_logic.status(task) == task_logic.LATE:
                            marker = "!"
                        else:
                            marker = "•"
                        details = " · ".join(
                            value for value in (
                                task.get("type") or "",
                                task.get("method") or "",
                                ", ".join(task.get("target_labels") or []),
                            ) if value
                        )
                        parcels = task_parcels(
                            task, parcel_paths_by_planting, location_paths)
                        parcel_names = ", ".join(dict.fromkeys(
                            path.rsplit(" › ", 1)[-1] for path in parcels))
                        parts.append('<div class="task-calendar-item">')
                        for series in task_logic.distinct_series(task):
                            image = images.get((series.get("crop") or "",
                                                series.get("variety") or ""))
                            if image:
                                alt = f"{series.get('crop') or ''} — {series.get('variety') or ''}"
                                parts.append(
                                    f'<img src="{html_escape(image)}" alt="{html_escape(alt)}">'
                                )
                        parts.append(f'{marker} {html_escape(details or "Tâche")}')
                        if parcel_names:
                            parts.append(
                                f'<span class="task-calendar-parcel"> · P. '
                                f'{html_escape(parcel_names)}</span>'
                            )
                        parts.append("</div>")
                    parts.append("</div>")
            parts.append("</div></div>")
            ui.html("".join(parts), sanitize=False)

        def print_month_pdf() -> None:
            month_print_view.refresh()
            ui.run_javascript("setTimeout(() => window.print(), 100)")

        @ui.refreshable
        def calendar_view() -> None:
            mode, anchor = cal["mode"], cal["anchor"]
            start, end = task_logic.calendar_range(mode, anchor)
            period.set_text(task_logic.period_label(mode, anchor))
            by_day = task_logic.planned_by_day(
                store.list_tasks(start, end), start, end, include_done=cal["show_done"])
            planned = [t for items in by_day.values() for t in items]
            images = image_urls([s for t in planned for s in t["series"]]) if planned else {}
            parcel_paths_by_planting, location_paths = parcel_data(planned)
            today = date.today().isoformat()
            compact = mode == "month"
            yearly = mode == "year"
            if mode == "month":
                weeks = task_logic.month_weeks(anchor)
            elif mode == "year":                                        # seulement les semaines avec une tâche
                weeks = task_logic.weeks_with_tasks(by_day.keys())
            else:
                weeks = [task_logic.week_days(anchor)]
            period_prefix = anchor[:7]                                  # mois : jours voisins estompés
            columns = "32px repeat(7,minmax(0,1fr))"
            if compact and weeks:
                with ui.element("div").classes("w-full").style(
                        f"display:grid;gap:4px;min-width:0;grid-template-columns:{columns}"):
                    ui.label("")
                    for name in task_logic.WEEKDAYS_FR:
                        ui.label(name).classes("text-xs text-grey-7 text-center font-medium")
            last_month = None
            for days in weeks:
                if mode == "year":                                      # intitulé du mois, une fois
                    ref = next(day for day in days if day in by_day)     # mois de la 1re tâche de la semaine
                    if ref[:7] != last_month:
                        last_month = ref[:7]
                        ui.label(task_logic.MONTHS_FR[int(ref[5:7]) - 1].capitalize()).classes(
                            "text-subtitle2 font-bold text-green-9 pt-2")
                grid = ui.element("div").classes("w-full" if compact or yearly else "w-full grid grid-cols-1 sm:grid-cols-7 gap-1")
                if compact:
                    grid.style(f"display:grid;gap:4px;grid-template-columns:{columns}")
                elif yearly:                                            # étiquette de semaine + jours avec tâche
                    grid.style("display:grid;gap:8px;grid-template-columns:76px minmax(0,1fr)")
                with grid:
                    week = date.fromisoformat(days[0]).isocalendar().week
                    if yearly:
                        with ui.column().classes("gap-0 items-center pt-1").tooltip("Semaine ISO"):
                            ui.label(f"S{week}").classes("text-sm text-grey-8 text-center font-bold")
                            ui.label(task_logic.week_span_label(days)).classes(
                                "text-center text-grey-6 leading-tight").style("font-size:10px")
                    elif compact:
                        ui.label(f"S{week}").classes(
                            "text-xs text-grey-7 text-center font-medium pt-2").tooltip("Semaine ISO")
                    # vue année : seulement les jours qui ont une tâche (cases plus grandes)
                    day_list = [d for d in days if d in by_day] if yearly else days
                    holder = (ui.element("div").style("display:flex;flex-wrap:wrap;gap:8px;min-width:0")
                              if yearly else nullcontext())
                    with holder:
                        for i, day in enumerate(day_list):
                            items = by_day.get(day, [])
                            faded = compact and not day.startswith(period_prefix)
                            if yearly:                                  # cases plus grandes, jours avec tâche seulement
                                cell = ui.column().classes("gap-1 p-2 rounded border border-grey-4").style(
                                    "flex:1 1 240px;max-width:480px;min-width:0")
                            else:
                                cell = ui.column().classes("gap-1 p-1 rounded border border-grey-4 w-full").style(
                                    f"min-height:{86 if compact else 120}px;min-width:0"
                                    + (";opacity:.45" if faded else ""))
                            cell.mark("task-cal-day", f"task-cal-day-{day}").props(f"data-day={day}")
                            cell.on("dragover", js_handler="(e) => { e.preventDefault(); "
                                                           "e.currentTarget.classList.add('cal-drop'); }")
                            cell.on("dragleave", js_handler="(e) => e.currentTarget.classList.remove('cal-drop')")
                            cell.on("drop", lambda e, day=day: move_to(e, day),
                                    js_handler="(e) => { e.preventDefault(); "
                                               "e.currentTarget.classList.remove('cal-drop'); "
                                               "emit(e.dataTransfer.getData('text/plain')); }")
                            if day == today:
                                cell.classes("bg-green-1")
                            with cell:
                                d = date.fromisoformat(day)
                                if yearly:                              # « lundi 16 » (+ le mois s'il change)
                                    head = f"{task_logic.WEEKDAYS_FULL_FR[d.weekday()]} {d.day}"
                                    if day[:7] != last_month:
                                        head += f" {task_logic.MONTHS_ABBR_FR[d.month - 1]}"
                                elif compact:
                                    head = f"{d.day}"
                                else:
                                    head = f"{task_logic.WEEKDAYS_FR[i]} {d.day:02d}/{d.month:02d}"
                                ui.label(head).classes(("text-sm" if yearly else "text-xs") + " font-bold cursor-pointer" + (
                                    " text-green-9" if day == today else " text-grey-8")).on(
                                    "click", lambda day=day: cal_go("week", day))
                                cap = 6 if compact else len(items)
                                if compact:
                                    with ui.element("div").classes("w-full").style(
                                        "display:grid;grid-template-columns:repeat(2,minmax(0,1fr));"
                                        "gap:2px;min-width:0"
                                    ):
                                        for t in items[:cap]:
                                            entry(t, images, compact, parcel_paths_by_planting,
                                                  location_paths)
                                else:
                                    for t in items[:cap]:
                                        entry(t, images, compact, parcel_paths_by_planting,
                                              location_paths)
                                if len(items) > cap:
                                    ui.label(f"+{len(items) - cap} autres").classes(
                                        "text-xs text-grey-7 cursor-pointer").on(
                                        "click", lambda day=day: cal_go("week", day))
            if not planned:
                ui.label("Aucune tâche planifiée sur cette période.").classes("text-grey-7 p-2")
            else:                                                       # légende des icônes
                with ui.row().classes("items-center gap-3 pt-2").mark("task-cal-legend"):
                    ui.label("Légende :").classes("text-xs text-grey-7")
                    for _tid, name, icon, color in task_logic.legend_for(planned):
                        with ui.row().classes("items-center no-wrap gap-1"):
                            ui.icon(icon).style(f"color:{color};font-size:20px")
                            ui.label(name).classes("text-xs")
                    with ui.row().classes("items-center no-wrap gap-1"):
                        ui.element("span").style("width:16px;height:12px;outline:3px solid #e53935;border-radius:2px")
                        ui.label("en retard").classes("text-xs")
                    if cal["show_done"]:
                        with ui.row().classes("items-center no-wrap gap-1"):
                            ui.element("span").style(
                                "width:16px;height:12px;outline:2px solid #2e7d32;border-radius:2px")
                            ui.label("faite").classes("text-xs")

        with cal_box:
            with ui.row().classes("w-full items-center gap-2 no-print"):
                mode_tg = ui.toggle({"week": "Semaine", "month": "Mois", "year": "Année"}, value=cal["mode"],
                                    on_change=lambda e: cal_go(e.value)).mark("task-cal-mode")
                ui.checkbox("Faites", value=cal["show_done"],
                            on_change=show_done_changed).props("dense")
                ui.space()
                ui.button(icon="chevron_left", on_click=lambda: cal_go(delta=-1)).props("flat round dense").mark("task-cal-prev")
                period = ui.label().classes("text-lg font-medium min-w-[12rem] text-center")
                ui.button(icon="chevron_right", on_click=lambda: cal_go(delta=1)).props("flat round dense").mark("task-cal-next")
                ui.button("Aujourd'hui", on_click=lambda: cal_go(anchor=date.today().isoformat())
                          ).props("flat no-caps")
                month_pdf_button = ui.button(
                    "PDF · mois", icon="picture_as_pdf", on_click=print_month_pdf,
                ).props("flat no-caps").tooltip(
                    "Imprimer le mois affiché ou l’enregistrer en PDF"
                ).mark("tasks-calendar-pdf-month")
                month_pdf_button.set_visibility(cal["mode"] == "month")
            calendar_view()
            month_print_view()

        with list_box:
            with ui.row().classes("w-full items-center gap-2 no-print"):
                ui.space()
                ui.button(icon="chevron_left", on_click=lambda: step(-1)).props("flat round dense")
                ui.label("Semaine")
                week_in = ui.number(value=view["week"], format="%d", min=1, max=53).props(
                    "dense outlined").classes("w-20")
                year_in = ui.number(value=view["year"], format="%d", min=1900, max=2200).props(
                    "dense outlined").classes("w-24")
                ui.button(icon="chevron_right", on_click=lambda: step(1)).props("flat round dense")
                ui.button("Aujourd'hui", on_click=lambda: set_week(*task_logic.iso_week())).props("flat no-caps")
                range_label = ui.label().classes("text-grey-7")
            with ui.row().classes("w-full items-center gap-2 no-print"):
                search = ui.input(placeholder="Rechercher un type, une série…").props(
                    "dense outlined clearable").classes("w-72")
                search.on_value_change(lambda e: (view.update(search=e.value or ""), content.refresh()))
                cbs = {"done": ui.checkbox("Faites", value=True, on_change=flag("done")),
                       "todo": ui.checkbox("À faire", value=True, on_change=flag("todo")),
                       "late": ui.checkbox("En retard", value=True, on_change=flag("late"))}
                ui.space()
                ui.button(icon="print", on_click=lambda: ui.run_javascript("window.print()")).props(
                    "flat round").tooltip("Imprimer")
                new_btn = ui.button("Ajouter une tâche", icon="add", on_click=lambda: open_dialog(None)).props(
                    "color=primary")
                if not store.writable:
                    new_btn.disable()

            def on_number(key: str):
                def handler(e) -> None:
                    if e.value is None:
                        return
                    if key == "week":
                        set_week(view["year"], int(e.value))
                    else:
                        set_week(int(e.value), view["week"])
                return handler

            week_in.on_value_change(on_number("week"))
            year_in.on_value_change(on_number("year"))
            content()

        # ------------------------------------------------------------ dialogue
        def default_date() -> str:
            monday, sunday = task_logic.week_bounds(view["year"], view["week"])
            today = date.today().isoformat()
            return today if monday <= today <= sunday else monday

        def open_dialog(task_id: int | None) -> None:
            if not store.writable:
                ui.notify(store.status or "Écriture impossible.", type="warning")
                return
            task = store.get_task(task_id) if task_id is not None else None
            if task_id is not None and task is None:
                ui.notify("Cette tâche n'existe plus.", type="warning")
                refresh_views()
                return
            editing = task is not None
            kind = task["kind"] if task else "planting"
            chosen = set(task["planting_ids"]) if task else set()
            chosen_loc = set(task["location_ids"]) if task else set()
            type_options = store.ref_options("task_type")
            type_id = task["task_type_id"] if task else next(iter(type_options), None)

            def methods(tid):
                return {r["task_method_id"]: r["method"] for r in store.ref_list("task_method", tid)} \
                    if tid else {}

            with ui.dialog() as dlg, ui.card().classes("w-[min(900px,96vw)] max-w-none"):
                ui.label("Modifier la tâche" if editing else "Ajouter une tâche").classes("text-xl font-bold")
                if editing and task["series"]:                  # raccourci vers la boîte de la série
                    with ui.row().classes("w-full items-center gap-1 flex-wrap"):
                        ui.label("Série :").classes("text-sm text-grey-7")
                        for serie in task["series"]:
                            ui.button(
                                f"{serie['crop']} — {serie['variety']}", icon="open_in_new",
                                on_click=lambda _e, pid=serie["planting_id"]: open_series_dialog(
                                    store, pid, refresh_views)).props(
                                "flat dense no-caps size=sm color=primary").tooltip(
                                "Ouvrir la boîte de la série")
                with ui.row().classes("w-full gap-6 items-start no-wrap"):
                    with ui.column().classes("w-[360px] gap-2"):
                        type_sel = ui.select(type_options, value=type_id, label="Type").props("outlined dense")
                        method_sel = ui.select(methods(type_id), value=task["task_method_id"] if task else None,
                                               label="Méthode").props("outlined dense clearable")
                        date_in = date_input("Date prévue", task["assigned_date"] if task
                                             else default_date())
                        done_in = date_input("Date de réalisation (vide = à faire)",
                                             task["completed_date"] if task else "", clearable=True)
                        with ui.row().classes("w-full no-wrap gap-2"):
                            dur_in = ui.number("Durée (jours)", value=task["duration"] if task else None,
                                               min=0, format="%d").props("outlined dense").classes("w-1/2")
                            labor_in = ui.input("Temps de travail (HH:MM)",
                                                value=task["labor_time"] if task else "00:00").props(
                                "outlined dense").classes("w-1/2")
                        desc_in = ui.textarea("Description", value=task["description"] or "" if task else "").props(
                            "outlined dense autogrow")
                        ui.separator()
                        if editing:
                            notes_panel(lambda: store.list_task_notes(task_id),
                                        lambda text: store.add_task_note(task_id, text),
                                        lambda nid, text: store.update_task_note(task_id, nid, text),
                                        lambda nid: store.delete_task_note(task_id, nid))
                        else:
                            ui.label("Enregistre la tâche pour pouvoir lui ajouter des notes."
                                     ).classes("text-caption text-grey-7")
                    with ui.column().classes("grow gap-2"):
                        # Une tâche vise des séries OU des emplacements (jamais les deux) : en
                        # modification, l'onglet de l'autre sorte est désactivé.
                        with ui.tabs(value="location" if kind == "location" else "series").props(
                                "dense align=left no-caps").classes("w-full") as target_tabs:
                            tab_series = ui.tab("series", label="Séries", icon="spa")
                            tab_loc = ui.tab("location", label="Emplacements", icon="place")
                        if editing:
                            (tab_series if kind == "location" else tab_loc).props("disable")
                        with ui.tab_panels(target_tabs, value=target_tabs.value).props(
                                "animated=false").classes("w-full").style("background:transparent"):
                            with ui.tab_panel("series").classes("p-0 gap-1"):
                                with ui.row().classes("w-full items-center no-wrap gap-2"):
                                    s_search = ui.input(placeholder="Filtrer les séries…").props(
                                        "dense outlined clearable").classes("grow")
                                    active_cb = ui.checkbox("Séries actives à la date prévue")
                                table = ui.table(
                                    columns=[{"name": "serie", "label": "Série", "field": "serie", "align": "left"},
                                             {"name": "emp", "label": "Emplacements", "field": "emp", "align": "left"}],
                                    rows=[], row_key="planting_id", selection="multiple",
                                ).props("dense flat bordered").classes("w-full max-h-[340px] overflow-auto")
                                table.bind_filter_from(s_search, "value")
                                with ui.row().classes("gap-1"):
                                    ui.button("Tout sélectionner", on_click=lambda: select_all(True)).props(
                                        "flat dense no-caps")
                                    ui.button("Aucune", on_click=lambda: select_all(False)).props(
                                        "flat dense no-caps")
                            with ui.tab_panel("location").classes("p-0 gap-1"):
                                ui.label("La tâche s'applique à l'emplacement, quel que soit le légume "
                                         "(ex. bâcher une parcelle).").classes("text-caption text-grey-7")
                                loc_search = ui.input(placeholder="Filtrer les emplacements…").props(
                                    "dense outlined clearable").classes("w-full")
                                loc_table = ui.table(
                                    columns=[{"name": "path", "label": "Emplacement", "field": "path",
                                              "align": "left"}],
                                    rows=[{"location_id": r["location_id"], "path": r["path"]}
                                          for r in store.list_locations()],
                                    row_key="location_id", selection="multiple",
                                ).props("dense flat bordered").classes("w-full max-h-[340px] overflow-auto")
                                loc_table.bind_filter_from(loc_search, "value")
                                loc_table.selected = [r for r in loc_table.rows
                                                      if r["location_id"] in chosen_loc]
                                with ui.row().classes("gap-1"):
                                    ui.button("Tout sélectionner",
                                              on_click=lambda: select_all_loc(True)).props("flat dense no-caps")
                                    ui.button("Aucun", on_click=lambda: select_all_loc(False)).props(
                                        "flat dense no-caps")
                with ui.row().classes("w-full justify-between"):
                    if editing:
                        def after_delete() -> None:
                            dlg.close()
                            ui.notify("Tâche supprimée.", type="positive")

                        ui.button(
                            "Supprimer", icon="delete",
                            on_click=lambda: delete(task_id, after_delete)
                        ).props("flat color=negative")
                    with ui.row():
                        ui.button("Annuler", on_click=dlg.close).props("flat")
                        ui.button("Enregistrer", icon="check",
                                  on_click=lambda: save()).props("color=primary")
            dlg.on("hide", dlg.delete)

            def load_rows() -> None:
                on = date_in.value if active_cb.value else None
                try:
                    data = store.list_series(on_date=on, only_active=bool(active_cb.value),
                                             include_ids=tuple(chosen))
                except Exception:
                    data = []
                known = {r["planting_id"] for r in data}
                for pid in chosen - known:                      # séries sans tâche de plantation
                    extra = store.get_series(pid)
                    if extra:
                        data.append(extra)
                table.rows = [{"planting_id": r["planting_id"], "serie": serie_label(r),
                               "emp": r.get("emplacements") or ""} for r in data]
                table.selected = [r for r in table.rows if r["planting_id"] in chosen]
                table.update()

            def on_select(e) -> None:
                visible = {r["planting_id"] for r in table.rows}
                chosen.difference_update(visible)
                chosen.update(r["planting_id"] for r in e.selection)

            def select_all(flag_: bool) -> None:
                visible = [r for r in table.rows]
                if flag_:
                    chosen.update(r["planting_id"] for r in visible)
                else:
                    chosen.difference_update(r["planting_id"] for r in visible)
                table.selected = [r for r in table.rows if r["planting_id"] in chosen]
                table.update()

            def on_select_loc(e) -> None:
                visible = {r["location_id"] for r in loc_table.rows}
                chosen_loc.difference_update(visible)
                chosen_loc.update(r["location_id"] for r in e.selection)

            def select_all_loc(flag_: bool) -> None:
                if flag_:
                    chosen_loc.update(r["location_id"] for r in loc_table.rows)
                else:
                    chosen_loc.clear()
                loc_table.selected = [r for r in loc_table.rows if r["location_id"] in chosen_loc]
                loc_table.update()

            def on_type(e) -> None:
                opts = methods(e.value)
                method_sel.options = opts
                if method_sel.value not in opts:
                    method_sel.value = None
                method_sel.update()

            def save() -> None:
                values = {
                    "task_type_id": type_sel.value, "task_method_id": method_sel.value,
                    "task_implement_id": (
                        task["task_implement_id"]
                        if task and task["task_method_id"] == method_sel.value else None
                    ), "assigned_date": date_in.value,
                    "completed_date": done_in.value, "duration": dur_in.value,
                    "labor_time": labor_in.value, "description": desc_in.value,
                    "planting_ids": sorted(chosen) if target_tabs.value == "series" else [],
                    "location_ids": sorted(chosen_loc) if target_tabs.value == "location" else [],
                }
                try:
                    store.save_task(values, task_id)
                except QropError as e:
                    notify_error(e)
                    return
                dlg.close()
                refresh_views()

            type_sel.on_value_change(on_type)
            active_cb.on_value_change(lambda e: load_rows())
            date_in.on_value_change(lambda e: load_rows() if active_cb.value else None)
            table.on_select(on_select)
            loc_table.on_select(on_select_loc)
            if kind == "planting":
                load_rows()
            dlg.open()

        # ------------------------------------------------------------ clavier
        def move_sel(delta: int) -> None:
            ids = [t["task_id"] for t in view["shown"]]
            if not ids:
                return
            if view["sel"] in ids:
                i = max(0, min(len(ids) - 1, ids.index(view["sel"]) + delta))
            else:
                i = 0 if delta > 0 else len(ids) - 1
            view["sel"] = ids[i]
            content.refresh()

        def selected_task() -> dict | None:
            return next((t for t in view["shown"] if t["task_id"] == view["sel"]), None)

        def on_key(e) -> None:
            if not e.action.keydown or view["tab"] != "liste":
                return
            name = (e.key.name or "").lower()
            t = selected_task()
            if name == "arrowdown":
                move_sel(1)
            elif name == "arrowup":
                move_sel(-1)
            elif t is None:
                return
            elif name == "arrowleft" and not t["completed_date"]:
                act(store.shift_task, t["task_id"], -7)
            elif name == "arrowright" and not t["completed_date"]:
                act(store.shift_task, t["task_id"], 7)
            elif name == "e":
                open_dialog(t["task_id"])
            elif name == "d":
                toggle_details(t["task_id"])
            elif name == "delete":
                delete(t["task_id"])
            elif name in (" ", "space"):
                if e.modifiers.ctrl:
                    ask_done_date(t["task_id"])
                else:
                    act(toggle_done, t["task_id"], bool(t["completed_date"]))

        def on_ctrl_key(e) -> None:
            if not e.action.keydown or not (e.modifiers.ctrl or e.modifiers.alt) or view["tab"] != "liste":
                return
            name = (e.key.name or "").lower()
            if name == "n":
                open_dialog(None)
            elif name == "f":
                search.run_method("focus")
            elif name in ("j", "k", "l"):
                key = {"j": "done", "k": "todo", "l": "late"}[name]
                cbs[key].value = not cbs[key].value      # déclenche le rafraîchissement

        ui.keyboard(on_key=on_key)                     # touches seules (ignorées dans les champs)
        ui.keyboard(on_key=on_ctrl_key, ignore=[])
