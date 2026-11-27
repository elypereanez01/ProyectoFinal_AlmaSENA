const storageKey = 'almasena-demo-v1';
const names = {
  instructor: 'Instructor', coordinacion: 'Coordinación', almacen: 'Almacén',
  administracion: 'Administración', subdireccion: 'Subdirección',
};
const initialState = () => ({
  materials: [
    { id: 'DEMO-001', name: 'Destornillador de práctica', stock: 5, minimum: 2 },
    { id: 'DEMO-002', name: 'Alicate de práctica', stock: 2, minimum: 2 },
  ],
  cart: {},
  requests: [],
});
function load() {
  try { return JSON.parse(localStorage.getItem(storageKey)) ?? initialState(); }
  catch { return initialState(); }
}
let state = load();
let role = 'instructor';

const content = document.querySelector('#content');
const message = document.querySelector('#message');
const title = document.querySelector('#panel-title');
const tabs = document.querySelector('#roles');
const escapeText = (text) => String(text).replace(/[&<>"']/g, (character) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[character]));
const button = (text, action, id = '', style = '') =>
  '<button type="button" class="' + style + '" data-action="' + action +
  '" data-id="' + id + '">' + text + '</button>';
const quantity = (value, min, max) =>
  '<label>Cantidad <input type="number" min="' + min + '" max="' + max +
  '" value="' + value + '" required></label>';
const list = (items, empty) => items.length ? '<div class="rows">' + items.join('') + '</div>'
  : '<p class="muted">' + empty + '</p>';
const materialFor = (id) => state.materials.find((item) => item.id === id);
const statusTag = (text) => '<span class="tag">' + text + '</span>';

function materialCard(item, controls) {
  const label = item.stock === 0 ? 'Agotado' : 'Disponible';
  return '<article class="row"><h3>' + item.name + '</h3><p><small>' + item.id +
    '</small> · Stock <strong>' + item.stock + '</strong> · ' + statusTag(label) +
    '</p>' + controls + '</article>';
}

function requestCard(request, controls = '') {
  const items = request.items.map(({ id, units }) => materialFor(id).name + ' × ' + units).join(', ');
  const reason = request.reason ? '<p><strong>Motivo:</strong> ' + escapeText(request.reason) + '</p>' : '';
  return '<article class="row"><h3>Solicitud #' + request.id + ' · Ficha 1001</h3><p>' +
    statusTag(request.status) + ' <small>' + escapeText(request.date) + '</small></p><p>' +
    items + '</p>' + reason + controls + '</article>';
}

function instructor() {
  const materials = state.materials.map((item) => {
    const available = item.stock - (state.cart[item.id] ?? 0);
    const controls = available > 0 ? '<div class="controls">' + quantity(1, 1, available) +
      button('Agregar al carrito', 'add', item.id) + '</div>' : '';
    return materialCard(item, controls);
  });
  const cart = Object.entries(state.cart).map(([id, units]) =>
    '<article class="row"><h3>' + materialFor(id).name + '</h3><div class="controls">' +
    quantity(units, 1, materialFor(id).stock) + button('Actualizar', 'update', id) +
    button('Quitar', 'remove', id, 'secondary') + '</div></article>');
  return '<p>Ficha asignada <strong>1001</strong></p>' + list(materials, 'Sin materiales.') +
    '<h3>Carrito</h3>' + list(cart, 'Aún no has agregado materiales.') +
    (cart.length ? button('Enviar solicitud', 'submit') : '') +
    '<h3 style="margin-top:1.2rem">Mis solicitudes</h3>' +
    list(state.requests.map((item) => requestCard(item)), 'Aún no hay solicitudes.');
}

function coordination() {
  return list(state.requests.map((item) => {
    const controls = item.status === 'Pendiente' ?
      '<div class="controls">' + button('Aprobar', 'approve', item.id) +
      '<label>Motivo de rechazo <input type="text" maxlength="250"></label>' +
      button('Rechazar', 'reject', item.id, 'secondary') + '</div>' : '';
    return requestCard(item, controls);
  }), 'Aún no hay solicitudes. Puedes enviar una desde Instructor.');
}

function warehouse() {
  const approvals = state.requests.filter((item) => item.status === 'Aprobada');
  return '<h3>Entregas pendientes</h3>' +
    list(approvals.map((item) => requestCard(item, button('Confirmar entrega', 'deliver', item.id))),
      'No hay solicitudes aprobadas.') +
    '<h3>Inventario</h3>' + list(state.materials.map((item) =>
      materialCard(item, '<p>Mínimo ' + item.minimum +
        (item.stock <= item.minimum ? ' · ' + statusTag('Stock bajo') : '') +
        '</p><div class="controls">' + quantity(1, 1, 100) +
        button('Reabastecer material', 'restock', item.id) +
        button('Quitar material', 'subtract', item.id, 'secondary') + '</div>')),
    'Sin materiales.');
}
function administration() {
  return '<h3>Usuarios de referencia</h3><ul>' + Object.values(names)
    .map((name) => '<li>' + name + ' de demostración</li>').join('') +
    '</ul><h3>Fichas</h3><p>1001 · Desarrollo de software · Instructor de demostración</p>' +
    '<h3>Materiales</h3>' + list(state.materials.map((item) => materialCard(item, '')), 'Sin materiales.');
}
function director() {
  const delivered = state.requests.filter((item) => item.status === 'Entregada').length;
  return '<div class="rows"><article class="row"><h3>Solicitudes registradas</h3><strong>' +
    state.requests.length + '</strong></article><article class="row"><h3>Solicitudes entregadas</h3><strong>' +
    delivered + '</strong></article></div>';
}
const panels = {
  instructor, coordinacion: coordination, almacen: warehouse,
  administracion: administration, subdireccion: director,
};

function render(note = '') {
  title.textContent = names[role];
  for (const tab of tabs.querySelectorAll('button')) {
    if (tab.dataset.role === role) tab.setAttribute('aria-current', 'page');
    else tab.removeAttribute('aria-current');
  }
  content.innerHTML = panels[role]();
  message.textContent = note;
}
function save(note) {
  try { localStorage.setItem(storageKey, JSON.stringify(state)); }
  catch { note += ' El navegador guardará el avance solo mientras la página esté abierta.'; }
  render(note);
}

function changeCart(action, id, units) {
  if (action === 'remove') {
    delete state.cart[id];
    return 'Material retirado del carrito.';
  }
  const requested = action === 'add' ? units + (state.cart[id] ?? 0) : units;
  if (requested > materialFor(id).stock) throw new Error('La cantidad supera las existencias.');
  state.cart[id] = requested;
  return 'Carrito actualizado.';
}
function submitRequest() {
  const items = Object.entries(state.cart).map(([id, units]) => ({ id, units }));
  if (!items.length || items.some(({ id, units }) => units > materialFor(id).stock)) {
    throw new Error('Revisa las cantidades del carrito antes de enviar.');
  }
  const id = state.requests.length + 1;
  const date = new Intl.DateTimeFormat('es-CO', {
    dateStyle: 'short', timeStyle: 'short', timeZone: 'America/Bogota',
  }).format(new Date());
  state.requests.push({ id, items, date, status: 'Pendiente' });
  state.cart = {};
  return 'Solicitud #' + id + ' enviada.';
}
function decide(action, request, reason) {
  if (request.status !== 'Pendiente') throw new Error('La solicitud ya fue revisada.');
  if (action === 'reject' && !reason) throw new Error('Escribe el motivo del rechazo.');
  request.status = action === 'approve' ? 'Aprobada' : 'Rechazada';
  request.reason = action === 'reject' ? reason : '';
  return 'Solicitud #' + request.id + ' ' + request.status.toLowerCase() + '.';
}
function deliver(request) {
  if (request.status !== 'Aprobada') throw new Error('La solicitud ya no está disponible para entrega.');
  if (request.items.some(({ id, units }) => units > materialFor(id).stock)) {
    throw new Error('Stock insuficiente. Reabastece el material para completar la entrega.');
  }
  for (const { id, units } of request.items) materialFor(id).stock -= units;
  request.status = 'Entregada';
  return 'Entrega confirmada.';
}
function adjustStock(action, item, units) {
  if (action === 'subtract' && units > item.stock) throw new Error('La cantidad supera las existencias.');
  item.stock += action === 'restock' ? units : -units;
  return 'Existencias actualizadas.';
}
tabs.addEventListener('click', (event) => {
  const tab = event.target.closest('button[data-role]');
  if (!tab) return;
  role = tab.dataset.role;
  render();
  title.focus();
});
document.querySelector('#reset').addEventListener('click', () => {
  state = initialState();
  role = 'instructor';
  save('Demostración reiniciada.');
});
content.addEventListener('click', (event) => {
  const control = event.target.closest('button[data-action]');
  if (!control) return;
  const { action, id } = control.dataset;
  const row = control.closest('.row');
  const input = row?.querySelector('input[type=number]');
  const request = state.requests.find((item) => String(item.id) === id);
  try {
    if (input && ['add', 'update', 'restock', 'subtract'].includes(action) && !input.reportValidity()) return;
    const units = input?.valueAsNumber;
    let note;
    switch (action) {
      case 'add': case 'update': case 'remove': note = changeCart(action, id, units); break;
      case 'submit': note = submitRequest(); break;
      case 'approve': case 'reject':
        note = decide(action, request, row.querySelector('input[type=text]').value.trim()); break;
      case 'deliver': note = deliver(request); break;
      case 'restock': case 'subtract': note = adjustStock(action, materialFor(id), units); break;
      default: return;
    }
    save(note);
  } catch (error) {
    message.textContent = error.message;
  }
});
render();
