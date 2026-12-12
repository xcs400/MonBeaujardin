"""Module Calendrier des tâches : suivi hebdomadaire (à faire / faites / en retard),
inspiré de https://qrop.frama.io/fr/use/task-calendar/"""
from __future__ import annotations

from datetime import date

from nicegui import ui

import appstate
import task_logic
from store import QropError
from ui_kit import confirm, notify_error, page_frame, require_db, serie_label

STATUS_ICON = {task_logic.DONE: ("check_circle", "positive", "Faite — cliquer pour annuler"),
               task_logic.TODO: ("radio_button_unchecked", "grey-7", "À faire — cliquer pour marquer faite aujourd'hui"),
               task_logic.LATE: ("error", "negative", "En retard — cliquer pour marquer faite aujourd'hui")}


def fr_day(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return d.strftime("%d/%m/%Y")


def render() -> None:
    store = appstate.STORE
    with page_frame("taches"):
        if not require_db():
            return
        y, w = task_logic.iso_week()
        view = {"year": y, "week": w, "search": "", "done": True, "todo": True, "late": True,
                "sel": None, "open": set(), "shown": []}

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
            for head, items in groups:
                with ui.row().classes("items-center gap-2 w-full px-2 pt-3 border-b-2 border-green-8"):
                    ui.element("span").style(
                        f"width:12px;height:12px;border-radius:50%;flex:none;"
                        f"background:{head.get('color') or '#66bb6a'}")
                    ui.label(head["type"]).classes("text-lg font-bold text-green-9")
                    ui.badge(str(len(items)), color="green-8")
                for t in items:
                    row_for(t)

        def row_for(t: dict) -> None:
            st = task_logic.status(t)
            icon, color, tip = STATUS_ICON[st]
            selected = view["sel"] == t["task_id"]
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
                with ui.column().classes("gap-0 grow min-w-0 cursor-pointer").on(
                        "click", lambda tid=t["task_id"]: open_dialog(tid)):
                    title = " · ".join(x for x in (t["type"], t["method"], t["implement"]) if x)
                    ui.label(title).classes("font-medium truncate")
                    n = len(t["target_labels"])
                    if t["description"]:
                        ui.label(t["description"]).classes("text-xs text-grey-7 truncate")
                    if n <= 1 or t["task_id"] in view["open"]:
                        for lab in t["target_labels"]:
                            ui.label(lab).classes("text-xs text-grey-8")
                    else:
                        ui.label(f"{t['target_labels'][0]} (+{n - 1})").classes("text-xs text-grey-8")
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

        def delete(tid: int) -> None:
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
            confirm(f"Supprimer la tâche « {task['type']} » ?", lambda: act(store.delete_task, tid))

        # ------------------------------------------------------------ en-tête
        def set_week(year: int, week: int) -> None:
            year, week = task_logic.clamp_week(year, week)
            if (year, week) == (view["year"], view["week"]):
                return
            view["year"], view["week"] = year, week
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

        with ui.row().classes("w-full items-center gap-2 no-print"):
            ui.label("Calendrier des tâches").classes("text-2xl font-bold")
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
                content.refresh()
                return
            editing = task is not None
            kind = task["kind"] if task else "planting"
            chosen = set(task["planting_ids"]) if task else set()
            type_options = store.ref_options("task_type")
            type_id = task["task_type_id"] if task else next(iter(type_options), None)

            def methods(tid):
                return {r["task_method_id"]: r["method"] for r in store.ref_list("task_method", tid)} \
                    if tid else {}

            def implements(mid):
                return {r["task_implement_id"]: r["implement"] for r in store.ref_list("task_implement", mid)} \
                    if mid else {}

            with ui.dialog() as dlg, ui.card().classes("w-[min(900px,96vw)] max-w-none"):
                ui.label("Modifier la tâche" if editing else "Ajouter une tâche").classes("text-xl font-bold")
                with ui.row().classes("w-full gap-6 items-start no-wrap"):
                    with ui.column().classes("w-[360px] gap-2"):
                        type_sel = ui.select(type_options, value=type_id, label="Type").props("outlined dense")
                        method_sel = ui.select(methods(type_id), value=task["task_method_id"] if task else None,
                                               label="Méthode").props("outlined dense clearable")
                        impl_sel = ui.select(
                            implements(task["task_method_id"] if task else None),
                            value=task["task_implement_id"] if task else None,
                            label="Outil").props("outlined dense clearable")
                        date_in = ui.input("Date prévue", value=task["assigned_date"] if task
                                           else default_date()).props("outlined dense")
                        done_in = ui.input("Date de réalisation (vide = à faire)",
                                           value=task["completed_date"] if task else "").props(
                            "outlined dense clearable")
                        with ui.row().classes("w-full no-wrap gap-2"):
                            dur_in = ui.number("Durée (jours)", value=task["duration"] if task else None,
                                               min=0, format="%d").props("outlined dense").classes("w-1/2")
                            labor_in = ui.input("Temps de travail (HH:MM)",
                                                value=task["labor_time"] if task else "00:00").props(
                                "outlined dense").classes("w-1/2")
                        desc_in = ui.textarea("Description", value=task["description"] or "" if task else "").props(
                            "outlined dense autogrow")
                    with ui.column().classes("grow gap-2"):
                        kind_tg = ui.toggle({"planting": "Séries", "location": "Emplacements"}, value=kind)
                        if editing:
                            kind_tg.disable()
                        with ui.column().classes("w-full gap-1") as box_series:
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
                        with ui.column().classes("w-full") as box_loc:
                            loc_options = {r["location_id"]: r["path"] for r in store.list_locations()
                                           if r["is_leaf"] or (task and r["location_id"] in task["location_ids"])}
                            loc_sel = ui.select(loc_options, value=task["location_ids"] if task else [],
                                                label="Emplacements", multiple=True).props(
                                "outlined dense use-chips").classes("w-full")
                with ui.row().classes("w-full justify-end"):
                    ui.button("Annuler", on_click=dlg.close).props("flat")
                    ui.button("Enregistrer", icon="check", on_click=lambda: save()).props("color=primary")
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

            def on_type(e) -> None:
                opts = methods(e.value)
                method_sel.options = opts
                if method_sel.value not in opts:
                    method_sel.value = None
                method_sel.update()

            def on_method(e) -> None:
                opts = implements(e.value)
                impl_sel.options = opts
                if impl_sel.value not in opts:
                    impl_sel.value = None
                impl_sel.update()

            def on_kind(e=None) -> None:
                box_series.set_visibility(kind_tg.value == "planting")
                box_loc.set_visibility(kind_tg.value == "location")

            def save() -> None:
                values = {
                    "task_type_id": type_sel.value, "task_method_id": method_sel.value,
                    "task_implement_id": impl_sel.value, "assigned_date": date_in.value,
                    "completed_date": done_in.value, "duration": dur_in.value,
                    "labor_time": labor_in.value, "description": desc_in.value,
                    "planting_ids": sorted(chosen) if kind_tg.value == "planting" else [],
                    "location_ids": list(loc_sel.value or []) if kind_tg.value == "location" else [],
                }
                try:
                    store.save_task(values, task_id)
                except QropError as e:
                    notify_error(e)
                    return
                dlg.close()
                content.refresh()

            type_sel.on_value_change(on_type)
            method_sel.on_value_change(on_method)
            kind_tg.on_value_change(on_kind)
            active_cb.on_value_change(lambda e: load_rows())
            table.on_select(on_select)
            on_kind()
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
            if not e.action.keydown:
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
            if not e.action.keydown or not (e.modifiers.ctrl or e.modifiers.alt):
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
