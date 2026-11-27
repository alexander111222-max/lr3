/* Общие функции публичного сайта: обращение к CGI-сервису, проверка форм, уведомления. */
'use strict';

const API = '/cgi-bin/public_api.py';

/** Запрос к CGI-сервису. GET — параметры в QUERY_STRING, POST — тело x-www-form-urlencoded. */
async function api(action, params = {}, method = 'GET') {
  const data = new URLSearchParams({ action, ...params });
  const opts = { method, credentials: 'same-origin', headers: { Accept: 'application/json' } };
  let url = API;
  if (method === 'GET') url += '?' + data.toString();
  else { opts.body = data; opts.headers['Content-Type'] = 'application/x-www-form-urlencoded'; }
  let res, json;
  try {
    res = await fetch(url, opts);
    json = await res.json();
  } catch (e) {
    throw { error: 'Сервер недоступен. Проверьте подключение', fields: {} };
  }
  if (!json.ok) throw json;
  return json;
}

function toast(text, isError = false) {
  const box = document.getElementById('toasts');
  if (!box) return alert(text);
  // модальный dialog находится в «верхнем слое» — переносим уведомления внутрь него, иначе их не видно
  const dlg = document.querySelector('dialog[open]');
  const host = dlg || document.body;
  if (box.parentNode !== host) host.appendChild(box);
  const t = document.createElement('div');
  t.className = 'toast' + (isError ? ' err' : '');
  t.textContent = text;
  box.appendChild(t);
  setTimeout(() => t.remove(), 4500);
}

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const money = v => Number(v).toLocaleString('ru-RU', { minimumFractionDigits: 0, maximumFractionDigits: 2 }) + ' ₽';
const fmtDate = s => s ? new Date(s + 'T00:00:00').toLocaleDateString('ru-RU') : '';
const isoDate = d => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const plural = (n, one, few, many) => {
  const m10 = n % 10, m100 = n % 100;
  return n + ' ' + (m10 === 1 && m100 !== 11 ? one : m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20) ? few : many);
};

/* --- проверка форм на стороне клиента (дублирует серверную, сервер — главный) --- */
const RULES = {
  phone: v => !v || /^\+?\d{10,15}$/.test(v.replace(/[\s()\-]/g, '')) || 'Формат: +7XXXXXXXXXX',
  email: v => !v || /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v) || 'Некорректный e-mail',
  last_name: v => /^[A-Za-zА-Яа-яЁё' .-]+$/.test(v) || 'Только буквы, пробел и дефис',
  first_name: v => /^[A-Za-zА-Яа-яЁё' .-]+$/.test(v) || 'Только буквы, пробел и дефис',
  promo: v => !v || /^[A-Za-z0-9]{4,20}$/.test(v) || '4–20 латинских букв и цифр',
  code: v => /^[A-Fa-f0-9]{8}$/.test(v) || '8 символов: цифры и буквы A–F',
};

function clearErrors(form) {
  form.querySelectorAll('.invalid').forEach(el => el.classList.remove('invalid'));
  form.querySelectorAll('.field-msg').forEach(el => el.remove());
  form.querySelectorAll('.form-error').forEach(el => (el.textContent = ''));
}

function markField(form, name, msg) {
  const el = form.elements[name];
  if (!el || !el.classList) return false;
  el.classList.add('invalid');
  const m = document.createElement('span');
  m.className = 'field-msg';
  m.textContent = msg;
  (el.closest('label') || el.parentNode).appendChild(m);
  return true;
}

/** Проверка формы: атрибуты HTML5 + правила RULES + доп. функция extra(form) -> {поле: сообщение} */
function validate(form, extra) {
  clearErrors(form);
  let ok = true;
  for (const el of form.elements) {
    if (!el.name || el.type === 'hidden' || el.type === 'submit') continue;
    const v = el.type === 'checkbox' ? el.checked : el.value.trim();
    let msg = '';
    if (!el.checkValidity()) msg = el.validity.valueMissing ? 'Обязательное поле' : el.validationMessage;
    else if (RULES[el.name] && typeof v === 'string' && v) { const r = RULES[el.name](v); if (r !== true) msg = r; }
    if (msg) { ok = false; markField(form, el.name, msg); }
  }
  if (extra) for (const [k, m] of Object.entries(extra(form) || {})) { ok = false; markField(form, k, m); }
  if (!ok) form.querySelector('.invalid')?.focus();
  return ok;
}

/** Показ ошибок, полученных от CGI-сервиса (поле -> сообщение) */
function showServerErrors(form, err) {
  let placed = false;
  for (const [k, m] of Object.entries(err.fields || {})) placed = markField(form, k, m) || placed;
  const box = form.querySelector('.form-error');
  if (box) box.textContent = err.error || 'Ошибка';
  if (!placed) toast(err.error || 'Ошибка', true);
}

const formData = form => Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, String(v).trim()]));

async function submitting(form, fn) {
  const btn = form.querySelector('[type=submit]');
  btn && (btn.disabled = true);
  try { await fn(); } catch (e) { showServerErrors(form, e); } finally { btn && (btn.disabled = false); }
}

/* --- сведения о гостинице (из таблицы app_setting) --- */
async function loadInfo() {
  try {
    const { info } = await api('info');
    document.querySelectorAll('[data-info]').forEach(el => {
      const v = info[el.dataset.info];
      if (v) el.textContent = v;
    });
    return info;
  } catch (e) { return {}; }
}

document.addEventListener('DOMContentLoaded', () => {
  loadInfo();
  document.querySelector('[data-toggle-nav]')?.addEventListener('click',
    () => document.getElementById('mainnav').classList.toggle('open'));
});
