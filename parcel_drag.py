"""Glisser-déposer du Parcellaire (souris et tactile), côté navigateur."""

SCRIPT = r"""
<style>
/* Souris uniquement : au doigt, le défilement de la page reste libre. */
@media (hover: hover) and (pointer: fine) {
    [data-drag-planting] { touch-action: none; user-select: none; cursor: grab; }
}
.parcel-drop { outline: 3px dashed #2e7d32; outline-offset: -3px; }
.parcel-ghost { position: fixed; z-index: 9999; pointer-events: none; display: none;
    background: #222; color: #fff; border-radius: 4px; padding: 4px 8px; font-size: 13px; }
/* « Séries à placer » reste à l'écran, à droite du tableau, pour pouvoir glisser. */
@media screen and (min-width: 900px) {
    .parcel-main { flex-wrap: nowrap !important; }
    .parcel-unplaced-panel { position: sticky; top: 70px; max-height: calc(100vh - 90px);
        overflow-y: auto; flex-wrap: nowrap !important; }
}
</style>
<script>
(() => {
    let drag = null, ghost = null, swallow = false;
    let pointerY = null;
    setInterval(() => {                       // défilement près des bords pendant un glisser
        if (!drag?.moved) return;
        if (pointerY < 90) window.scrollBy(0, -15);
        else if (pointerY > innerHeight - 60) window.scrollBy(0, 15);
    }, 30);
    const clean = () => {
        document.querySelectorAll('.parcel-drop').forEach(e => e.classList.remove('parcel-drop'));
        if (ghost) ghost.style.display = 'none';
        drag = null;
    };
    function target(e) {
        const row = document.elementFromPoint(e.clientX, e.clientY)?.closest('[data-loc]');
        if (!row) return null;
        const to = Number(row.dataset.loc);
        if (to !== drag.from) return {row, to, days: 0};
        const width = row.querySelector('[data-timeline]').getBoundingClientRect().width;
        return {row, to, days: Math.round((e.clientX - drag.x) * 365 / width)};
    }
    function describe(t) {
        if (!t) return 'Dépose sur une ligne';
        if (t.to !== drag.from) return 'Placer ici';
        const day = new Date(drag.start + 'T12:00:00');
        day.setDate(day.getDate() + t.days);
        return 'Plantation : ' + day.toLocaleDateString('fr-FR');
    }
    document.addEventListener('pointerdown', e => {
        swallow = false;
        const item = e.target.closest?.('[data-drag-planting]');
        if (!item || e.button !== 0 || e.pointerType === 'touch') return;
        e.preventDefault();
        drag = {planting: Number(item.dataset.dragPlanting), start: item.dataset.start,
            from: item.dataset.from ? Number(item.dataset.from) : null,
            x: e.clientX, y: e.clientY, moved: false};
    });
    document.addEventListener('pointermove', e => {
        if (!drag) return;
        if (!drag.moved && Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 6) return;
        drag.moved = true;
        pointerY = e.clientY;
        if (!ghost) {
            ghost = document.createElement('div');
            ghost.className = 'parcel-ghost';
            document.body.appendChild(ghost);
        }
        document.querySelectorAll('.parcel-drop').forEach(el => el.classList.remove('parcel-drop'));
        const t = target(e);
        t?.row.classList.add('parcel-drop');
        ghost.textContent = describe(t);
        ghost.style.cssText = `display:block;left:${e.clientX + 14}px;top:${e.clientY + 14}px`;
    });
    document.addEventListener('pointerup', e => {
        if (!drag) return;
        const t = drag.moved ? target(e) : null;
        swallow = drag.moved;
        if (t && (t.to !== drag.from || t.days)) {
            emitEvent('parcel_drop', {planting: drag.planting, from: drag.from,
                to: t.to, days: t.days});
        }
        clean();
    });
    document.addEventListener('pointercancel', clean);
    // Le clic qui suit un glissement n'ouvre pas la série.
    document.addEventListener('click', e => {
        if (swallow) { e.stopPropagation(); e.preventDefault(); swallow = false; }
    }, true);
})();
</script>
"""
