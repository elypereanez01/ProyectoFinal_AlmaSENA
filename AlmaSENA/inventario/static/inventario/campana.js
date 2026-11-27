const campana = document.querySelector('#campana');
const contador = document.querySelector('#contador-avisos');
let ocupada = false;
let aperturaPendiente = false;

function mostrarTotal(total) {
    contador.textContent = String(total);
    contador.hidden = total === 0;
    contador.setAttribute('aria-label', total + ' notificaciones nuevas');
}

async function actualizarCampana(abrir = false) {
    aperturaPendiente ||= abrir;
    if (ocupada) return;
    ocupada = true;
    const cargarLista = aperturaPendiente && campana.open;
    aperturaPendiente = false;
    try {
        const url = campana.dataset.url;
        const respuesta = await fetch(url + (cargarLista ? '?abrir=1' : ''), {cache: 'no-store'});
        if (!respuesta.ok) return;
        const datos = await respuesta.json();
        mostrarTotal(datos.total);
        if (cargarLista && campana.open) {
            document.querySelector('#lista-avisos').innerHTML = datos.html;
            if (datos.ids.length) {
                const cuerpo = new URLSearchParams();
                datos.ids.forEach(id => cuerpo.append('aviso', id));
                const lectura = await fetch(url, {
                    method: 'POST', body: cuerpo,
                    headers: {'X-CSRFToken': campana.querySelector('[name=csrfmiddlewaretoken]').value}
                });
                if (lectura.ok) mostrarTotal((await lectura.json()).total);
            }
        }
    } catch {
        // El siguiente sondeo vuelve a intentar la consulta.
    } finally {
        ocupada = false;
        if (aperturaPendiente) actualizarCampana();
    }
}
campana.addEventListener('toggle', () => actualizarCampana(campana.open));
document.addEventListener('visibilitychange', () => {
    if (!document.hidden) actualizarCampana();
});
actualizarCampana();
setInterval(() => { if (!document.hidden) actualizarCampana(); }, 10000);
