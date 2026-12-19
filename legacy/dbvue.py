import sqlite3
import sys
from pathlib import Path
from datetime import date, datetime
import io

import pandas as pd
import streamlit as st

# Permet `streamlit run legacy/dbvue.py` depuis la racine du dépôt.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monbeaujardin.paths import DATA_DIR  # noqa: E402

st.set_page_config(page_title="DBGARDEN — Administration", page_icon="🌱", layout="wide")

DB_PATH = DATA_DIR / "dbgarden.db"

st.title("DBGARDEN — Administration de la base")
st.caption("Interface CRUD SQLite : consultation, ajout, modification et suppression des enregistrements.")

if not DB_PATH.exists():
    st.error(f"Base introuvable : {DB_PATH}. Placez dbgarden.db dans le dossier data/ du dépôt.")
    st.stop()

def connect():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con

def objects(con, kind):
    return [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type=? AND name NOT LIKE 'sqlite_%' ORDER BY name",
        (kind,)
    ).fetchall()]

def qi(name):
    return '"' + name.replace('"', '""') + '"'

def table_info(con, table):
    return [dict(r) for r in con.execute(f"PRAGMA table_info({qi(table)})")]

def foreign_keys(con, table):
    return [dict(r) for r in con.execute(f"PRAGMA foreign_key_list({qi(table)})")]

def pk_columns(info):
    return [c["name"] for c in sorted((x for x in info if x["pk"]), key=lambda x: x["pk"])]

def label_for_row(row, cols):
    preferred = ["name", "crop", "variety", "family", "keyword", "category", "type",
                 "method", "implement", "reason", "role", "first_name", "filename",
                 "description", "content", "abbreviation", "fullname"]
    parts = []
    for c in preferred:
        if c in cols and row[c] not in (None, ""):
            parts.append(str(row[c]).replace("\n", " ")[:70])
            if len(parts) == 2:
                break
    return " — ".join(parts) if parts else str(dict(row))

def fk_options(con, fk):
    target = fk["table"]
    rows = con.execute(f"SELECT * FROM {qi(target)} LIMIT 1000").fetchall()
    target_info = table_info(con, target)
    target_pk = pk_columns(target_info)
    target_col = fk["to"] or (target_pk[0] if target_pk else None)
    if not target_col:
        return []
    cols = [c["name"] for c in target_info]
    return [(None, "— Aucun —")] + [
        (r[target_col], f"{r[target_col]} · {label_for_row(r, cols)}") for r in rows
    ]

def read_value(row, col):
    v = row[col]
    return None if v is None else v

def input_for_column(con, table, col, current, fk_by_col, key):
    name, typ = col["name"], (col["type"] or "").upper()
    if name in fk_by_col:
        fk = fk_by_col[name]
        opts = fk_options(con, fk)
        values = [x[0] for x in opts]
        labels = {x[0]: x[1] for x in opts}
        if current not in values:
            values = [current] + values
            labels[current] = f"{current} · valeur actuelle (référence non listée)"
        idx = values.index(current) if current in values else 0
        return st.selectbox(name, values, index=idx, format_func=lambda x: labels.get(x, str(x)), key=key)
    if "BLOB" in typ or name == "data":
        st.caption(f"{name} : contenu binaire non éditable depuis cette interface.")
        return current
    if "BOOL" in typ or name in ("finished", "greenhouse", "in_greenhouse", "is_default"):
        return st.checkbox(name, value=bool(current) if current is not None else False, key=key)
    if "INT" in typ:
        return st.number_input(name, value=int(current) if current is not None else 0,
                               step=1, key=key)
    if any(x in typ for x in ("REAL", "FLOA", "DOUB", "NUM")):
        return st.number_input(name, value=float(current) if current is not None else 0.0,
                               format="%.6f", key=key)
    if name in ("date", "assigned_date", "completed_date") and current:
        try:
            return st.text_input(name, value=str(current), help="Format conseillé : AAAA-MM-JJ", key=key)
        except Exception:
            pass
    if name in ("content", "description") or (current and len(str(current)) > 100):
        return st.text_area(name, value="" if current is None else str(current), height=110, key=key)
    return st.text_input(name, value="" if current is None else str(current), key=key)

with connect() as con:
    tables = objects(con, "table")
    views = objects(con, "view")
    table_counts = {t: con.execute(f"SELECT COUNT(*) FROM {qi(t)}").fetchone()[0] for t in tables}

with st.sidebar:
    st.header("Navigation")
    section = st.radio("Type d'objet", ["Tables", "Vues"], horizontal=True)
    names = tables if section == "Tables" else views
    selected = st.selectbox("Objet", names)
    st.divider()
    st.metric("Tables", len(tables))
    st.metric("Vues", len(views))
    st.caption("Les vues sont consultables uniquement. Les tables système SQLite sont masquées.")

if section == "Vues":
    with connect() as con:
        df = pd.read_sql_query(f"SELECT * FROM {qi(selected)}", con)
    st.subheader(f"Vue : {selected}")
    st.info("Une vue est en lecture seule. Modifiez les tables sources correspondantes.")
    st.dataframe(df, use_container_width=True, hide_index=True)
    st.download_button("Exporter en CSV", df.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"{selected}.csv", mime="text/csv")
    st.stop()

with connect() as con:
    info = table_info(con, selected)
    fks = foreign_keys(con, selected)
    pks = pk_columns(info)
    columns = [c["name"] for c in info]
    fk_by_col = {fk["from"]: fk for fk in fks}

st.subheader(f"Table : {selected}")
col_a, col_b, col_c = st.columns(3)
col_a.metric("Enregistrements", table_counts.get(selected, 0))
col_b.metric("Colonnes", len(columns))
col_c.metric("Clé primaire", ", ".join(pks) if pks else "Aucune")

with st.expander("Structure et relations", expanded=False):
    st.dataframe(pd.DataFrame([{
        "Colonne": c["name"], "Type": c["type"], "PK": "Oui" if c["pk"] else "",
        "Obligatoire": "Oui" if c["notnull"] else "",
        "Valeur par défaut": c["dflt_value"]
    } for c in info]), use_container_width=True, hide_index=True)
    if fks:
        st.write("Clés étrangères")
        st.dataframe(pd.DataFrame([{
            "Colonne": x["from"], "Table cible": x["table"], "Colonne cible": x["to"],
            "Suppression": x["on_delete"]
        } for x in fks]), use_container_width=True, hide_index=True)

tab_view, tab_edit, tab_add, tab_delete = st.tabs(["Données", "Modifier", "Ajouter", "Supprimer"])

with tab_view:
    search = st.text_input("Filtrer les lignes (recherche dans les colonnes affichées)", key=f"search_{selected}")
    page_size = st.selectbox("Lignes par page", [25, 50, 100, 250, 500], index=1)
    page = st.number_input("Page", min_value=1, value=1, step=1)
    with connect() as con:
        df = pd.read_sql_query(f"SELECT * FROM {qi(selected)}", con)
    if search:
        mask = df.astype(str).apply(lambda s: s.str.contains(search, case=False, na=False)).any(axis=1)
        df = df[mask]
    total = len(df)
    start = (page - 1) * page_size
    st.caption(f"{total} ligne(s) correspondant au filtre.")
    st.dataframe(df.iloc[start:start + page_size], use_container_width=True, hide_index=True)
    st.download_button("Exporter cette table en CSV", df.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"{selected}.csv", mime="text/csv")
    if len(df) == 0:
        st.info("Aucune donnée à afficher.")

with tab_edit:
    st.write("Sélectionnez un enregistrement par sa clé primaire, puis modifiez ses champs.")
    if not pks:
        st.warning("Cette table n'a pas de clé primaire détectée : modification individuelle désactivée.")
    else:
        with connect() as con:
            rows = [
                dict(r)
                for r in con.execute(
                    f"SELECT * FROM {qi(selected)} ORDER BY "
                    f"{', '.join(qi(x) for x in pks)} LIMIT 5000"
                ).fetchall()
            ]

        def pk_label(r):
            return " / ".join(str(r[k]) for k in pks) + " — " + label_for_row(r, columns)
        chosen = st.selectbox("Enregistrement", rows, format_func=pk_label, key=f"edit_row_{selected}") if rows else None
        if chosen is None:
            st.info("Aucun enregistrement dans cette table.")
        else:
            with st.form(f"edit_form_{selected}"):
                vals = {}
                for c in info:
                    n = c["name"]
                    if n in pks and len(pks) == 1 and c["type"].upper().startswith("INTEGER"):
                        st.text_input(n, value=str(chosen[n]), disabled=True)
                        vals[n] = chosen[n]
                    else:
                        vals[n] = input_for_column(con, selected, c, chosen[n], fk_by_col, f"edit_{selected}_{n}")
                submitted = st.form_submit_button("Enregistrer les modifications", type="primary")
            if submitted:
                try:
                    set_cols = [n for n in columns if n not in pks]
                    if not set_cols:
                        st.warning("Aucune colonne modifiable.")
                    else:
                        where = " AND ".join(f"{qi(k)} = ?" for k in pks)
                        params = [vals[n] for n in set_cols] + [chosen[k] for k in pks]
                        with connect() as con:
                            con.execute(f"UPDATE {qi(selected)} SET " +
                                        ", ".join(f"{qi(n)} = ?" for n in set_cols) +
                                        f" WHERE {where}", params)
                            con.commit()
                        st.success("Enregistrement modifié.")
                        st.rerun()
                except sqlite3.IntegrityError as e:
                    st.error(f"Contrainte SQLite : {e}")
                except Exception as e:
                    st.error(f"Erreur : {e}")

with tab_add:
    st.write("Créez un nouvel enregistrement. Les clés primaires INTEGER auto-incrémentées sont générées par SQLite.")
    with st.form(f"add_form_{selected}"):
        new_vals = {}
        for c in info:
            n = c["name"]
            if c["pk"] and c["type"].upper().startswith("INTEGER"):
                st.caption(f"{n} : généré automatiquement")
                continue
            default = c["dflt_value"]
            if default is not None:
                try:
                    default = default.strip("'")
                    if default.upper() == "CURRENT_DATE":
                        default = date.today().isoformat()
                except Exception:
                    pass
            new_vals[n] = input_for_column(con, selected, c, default, fk_by_col, f"add_{selected}_{n}")
        add_submit = st.form_submit_button("Créer l'enregistrement", type="primary")
    if add_submit:
        try:
            insert_cols = list(new_vals)
            with connect() as con:
                if insert_cols:
                    con.execute(f"INSERT INTO {qi(selected)} ({', '.join(qi(x) for x in insert_cols)}) "
                                f"VALUES ({', '.join('?' for _ in insert_cols)})",
                                [new_vals[x] for x in insert_cols])
                else:
                    con.execute(f"INSERT INTO {qi(selected)} DEFAULT VALUES")
                con.commit()
            st.success("Enregistrement créé.")
            st.rerun()
        except sqlite3.IntegrityError as e:
            st.error(f"Contrainte SQLite : {e}")
        except Exception as e:
            st.error(f"Erreur : {e}")

with tab_delete:
    st.warning("La suppression est définitive. Les règles CASCADE / SET NULL définies dans la base s'appliquent.")
    if not pks:
        st.warning("Sans clé primaire, suppression individuelle désactivée.")
    else:
        with connect() as con:
            rows = [
                dict(r)
                for r in con.execute(
                    f"SELECT * FROM {qi(selected)} ORDER BY "
                    f"{', '.join(qi(x) for x in pks)} LIMIT 5000"
                ).fetchall()
            ]

        chosen_del = st.selectbox("Enregistrement à supprimer", rows,
                                  format_func=lambda r: " / ".join(str(r[k]) for k in pks) + " — " + label_for_row(r, columns),
                                  key=f"delete_row_{selected}") if rows else None
        confirm = st.checkbox("Je confirme la suppression définitive", key=f"confirm_del_{selected}")
        if st.button("Supprimer", type="primary", disabled=(chosen_del is None or not confirm)):
            try:
                where = " AND ".join(f"{qi(k)} = ?" for k in pks)
                with connect() as con:
                    con.execute(f"DELETE FROM {qi(selected)} WHERE {where}", [chosen_del[k] for k in pks])
                    con.commit()
                st.success("Enregistrement supprimé.")
                st.rerun()
            except sqlite3.IntegrityError as e:
                st.error(f"Suppression refusée par une contrainte : {e}")
            except Exception as e:
                st.error(f"Erreur : {e}")

st.divider()
st.subheader("Sauvegarde")
st.caption("Téléchargez une copie de la base avant toute opération importante.")
try:
    st.download_button("Télécharger dbgarden.db", DB_PATH.read_bytes(),
                       file_name="dbgarden_backup.db", mime="application/octet-stream")
except OSError as e:
    st.error(f"Impossible de lire la base : {e}")
