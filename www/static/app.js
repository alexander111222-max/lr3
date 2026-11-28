/* Портал сотрудников: интерактивность поверх страниц, сформированных CGI-сервисом. */
'use strict';

document.addEventListener('submit', e => {
  const form = e.target;
  const msg = form.getAttribute('data-confirm');
  if (msg && !window.confirm(msg)) { e.preventDefault(); return; }
  // проверка обязательных полей до отправки (сервер всё равно проверит повторно)
  let bad = null;
  form.querySelectorAll('[required]').forEach(el => {
    const empty = el.type === 'checkbox' ? !el.checked : !el.value.trim();
    el.classList.toggle('invalid', empty || !el.checkValidity());
    if ((empty || !el.checkValidity()) && !bad) bad = el;
  });
  if (bad) { e.preventDefault(); bad.focus(); return; }
  const btn = form.querySelector('button[type=submit]');
  if (btn) setTimeout(() => { btn.disabled = true; btn.textContent = 'Подождите…'; }, 0);
});

document.addEventListener('click', e => {
  if (e.target.closest('[data-print]')) window.print();
  if (e.target.closest('[data-toggle-sidebar]')) document.getElementById('sidebar').classList.toggle('open');
});

document.addEventListener('DOMContentLoaded', () => {
  // фильтр строк в длинных таблицах
  document.querySelectorAll('table.data').forEach(t => {
    if (t.tBodies[0] && t.tBodies[0].rows.length > 12) {
      const inp = document.createElement('input');
      inp.type = 'search'; inp.placeholder = 'Быстрый поиск в таблице…'; inp.className = 'table-filter';
      (t.closest('.table-wrap') || t).before(inp);
      inp.addEventListener('input', () => {
        const q = inp.value.toLowerCase();
        for (const r of t.tBodies[0].rows) r.hidden = q && !r.textContent.toLowerCase().includes(q);
      });
    }
  });
  // шахматка обновляется каждые 60 секунд
  if (document.querySelector('.board')) setTimeout(() => location.reload(), 60000);
  // скрываем сообщение об успехе через 6 секунд и убираем ?msg= из адреса
  const ok = document.querySelector('.alert-ok');
  if (ok) {
    setTimeout(() => (ok.style.display = 'none'), 6000);
    const u = new URL(location.href);
    if (u.searchParams.has('msg')) { u.searchParams.delete('msg'); history.replaceState(null, '', u); }
  }
  // дата выезда не раньше даты заезда
  const ci = document.getElementById('f-check_in'), co = document.getElementById('f-check_out');
  if (ci && co) ci.addEventListener('change', () => { co.min = ci.value; if (co.value && co.value <= ci.value) co.value = ''; });
});
