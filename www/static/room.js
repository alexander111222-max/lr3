/* Страница номера: большая галерея с полноэкранным просмотром, описание, удобства, правила,
   отзывы по категории, проверка цены на даты и бронирование (booking.js). */
'use strict';

const ICONS = { wifi: '📶', tv: '📺', snow: '❄️', lock: '🔒', desk: '🖥️', sofa: '🛋️', view: '🌅', bottle: '🍾',
  coffee: '☕', bath: '🛁', shower: '🚿', robe: '🥻', spa: '♨️', dryer: '💨', soap: '🧴', kettle: '🍵', quiet: '🔇',
  iron: '👔', check: '✓' };

let cat = null;
let photos = [];
let lbIndex = 0;
let lastQuote = null;

/* ---------- галерея и полноэкранный просмотр ---------- */
function renderPhotos() {
  const g = document.getElementById('photoGrid');
  const main = photos[0], rest = photos.slice(1, 5);
  g.innerHTML = `
    <button type="button" class="pg-main" data-i="0"><img src="${esc(main.url)}" alt="${esc(main.caption)}"><span class="pg-count">📷 ${photos.length} фото</span></button>
    <div class="pg-side">${rest.map((p, i) => `
      <button type="button" class="pg-thumb" data-i="${i + 1}"><img src="${esc(p.url)}" alt="${esc(p.caption)}">
        ${i === rest.length - 1 ? `<span class="pg-more">Все фото · ${photos.length}</span>` : ''}</button>`).join('')}
    </div>`;
  g.querySelectorAll('[data-i]').forEach(b => b.addEventListener('click', () => openLightbox(+b.dataset.i)));
}

function showLb(i) {
  lbIndex = (i + photos.length) % photos.length;
  const p = photos[lbIndex];
  const img = document.getElementById('lbImg');
  img.src = p.url;
  img.alt = p.caption || '';
  document.getElementById('lbCap').textContent = `${p.caption || ''} · ${lbIndex + 1} из ${photos.length}`;
  document.querySelectorAll('#lbThumbs button').forEach((b, k) => b.classList.toggle('on', k === lbIndex));
}

function openLightbox(i) {
  const lb = document.getElementById('lightbox');
  lb.hidden = false;
  document.body.style.overflow = 'hidden';
  showLb(i);
  lb.querySelector('.lb-close').focus();
}

function closeLightbox() {
  document.getElementById('lightbox').hidden = true;
  document.body.style.overflow = '';
}

function initLightbox() {
  const lb = document.getElementById('lightbox');
  document.getElementById('lbThumbs').innerHTML = photos.map((p, i) =>
    `<button type="button" data-i="${i}" aria-label="Фото ${i + 1}"><img src="${esc(p.url)}" alt=""></button>`).join('');
  lb.querySelectorAll('#lbThumbs button').forEach(b => b.addEventListener('click', () => showLb(+b.dataset.i)));
  lb.querySelector('.lb-prev').addEventListener('click', () => showLb(lbIndex - 1));
  lb.querySelector('.lb-next').addEventListener('click', () => showLb(lbIndex + 1));
  lb.querySelector('.lb-close').addEventListener('click', closeLightbox);
  lb.addEventListener('click', e => { if (e.target === lb) closeLightbox(); });
  document.addEventListener('keydown', e => {
    if (lb.hidden) return;
    if (e.key === 'Escape') closeLightbox();
    if (e.key === 'ArrowLeft') showLb(lbIndex - 1);
    if (e.key === 'ArrowRight') showLb(lbIndex + 1);
  });
  let x0 = null;      // листание пальцем на телефоне
  lb.addEventListener('touchstart', e => { x0 = e.touches[0].clientX; }, { passive: true });
  lb.addEventListener('touchend', e => {
    if (x0 === null) return;
    const dx = e.changedTouches[0].clientX - x0;
    if (Math.abs(dx) > 40) showLb(lbIndex + (dx < 0 ? 1 : -1));
    x0 = null;
  });
}

/* ---------- содержимое ---------- */
function renderInfo(info) {
  document.title = `${cat.name} — ${info.hotel_name || 'Гостиница'}`;
  document.getElementById('roomName').textContent = 'Номер «' + cat.name + '»';
  document.getElementById('crumbName').textContent = cat.name;
  document.getElementById('roomSub').innerHTML =
    [`${esc(cat.area_m2)} м²`, `до ${plural(cat.max_guests, 'гостя', 'гостей', 'гостей')}`, esc(cat.view_type || ''),
     esc(info.hotel_address || '')].filter(Boolean).map(t => `<span>${t}</span>`).join('');
  if (cat.rating) {
    document.getElementById('ratingBox').hidden = false;
    document.getElementById('ratingVal').textContent = Number(cat.rating).toFixed(1);
    document.getElementById('ratingCnt').textContent =
      (cat.rating >= 4.5 ? 'Превосходно' : cat.rating >= 4 ? 'Очень хорошо' : 'Хорошо') + ' · ' +
      plural(cat.reviews_count, 'отзыв', 'отзыва', 'отзывов');
  }
  document.getElementById('facts').innerHTML = [
    ['📐', 'Площадь', `${cat.area_m2} м²`],
    ['👥', 'Вместимость', `${cat.capacity} основных + ${cat.extra_beds} доп.`],
    ['🛏️', 'Кровать', cat.bed_type],
    ['🌅', 'Вид из окна', cat.view_type],
    ['🏢', 'Расположение', cat.floors_text],
    ['🚪', 'Номеров категории', cat.rooms_count],
  ].filter(f => f[2]).map(([i, k, v]) => `<div class="fact"><span class="fi">${i}</span><div><small>${k}</small><b>${esc(v)}</b></div></div>`).join('');
  document.getElementById('roomDesc').textContent = cat.long_description || cat.description;

  const groups = {};
  for (const a of cat.amenities || []) (groups[a.group] = groups[a.group] || []).push(a);
  document.getElementById('amenities').innerHTML = Object.entries(groups).map(([g, items]) => `
    <div class="amen-group"><h3>${esc(g)}</h3><ul>${items.map(a =>
      `<li><span class="ai">${ICONS[a.icon] || '✓'}</span>${esc(a.name)}</li>`).join('')}</ul></div>`).join('');

  document.getElementById('rules').innerHTML = [
    ['Заезд', `с ${info.checkin_time || '14:00'}`], ['Выезд', `до ${info.checkout_time || '12:00'}`],
    ['Ранний заезд / поздний выезд', 'полсуток; после 18:00 — полные сутки'],
    ['Отмена', cat.policy_text || ''], ['Подтверждение', 'после оплаты первых суток; неоплаченная бронь аннулируется через 60 минут'],
    ['Дополнительное место', cat.extra_beds ? `до ${cat.extra_beds} доп. мест по запросу` : 'не предусмотрено'],
    ['Завтрак', 'включён, «шведский стол», 7:00–11:00'], ['Курение', 'запрещено'],
  ].map(([k, v]) => `<div class="rule"><b>${esc(k)}</b><span>${esc(v)}</span></div>`).join('');
  document.getElementById('priceFrom').textContent = money(cat.price_from);
}

function renderReviews(reviews, dist) {
  const total = Object.values(dist).reduce((a, b) => a + b, 0);
  document.getElementById('reviewsSummary').innerHTML = total ? `
    <div class="rs-score"><b>${Number(cat.rating).toFixed(1)}</b><div class="stars-ro">${'★'.repeat(Math.round(cat.rating))}${'☆'.repeat(5 - Math.round(cat.rating))}</div>
      <small>${plural(total, 'отзыв', 'отзыва', 'отзывов')}</small></div>
    <div class="rs-bars">${[5, 4, 3, 2, 1].map(s => `
      <div class="rs-row"><span>${s} ★</span><div class="bar"><i style="width:${total ? Math.round(100 * dist[s] / total) : 0}%"></i></div><span>${dist[s]}</span></div>`).join('')}
    </div>` : '<p class="muted">Об этом номере пока нет отзывов.</p>';
  document.getElementById('reviewsList').innerHTML = reviews.map(r => `
    <article class="card review">
      <div class="rv-head"><span class="avatar-round">${esc(r.author[0])}</span>
        <div><b>${esc(r.author)}</b><small class="muted">${fmtDate(r.created)} · ${plural(r.nights, 'ночь', 'ночи', 'ночей')}</small></div>
        <span class="rv-score">${r.rating}</span></div>
      <h3>${esc(r.title)}</h3><p>${esc(r.body)}</p>
      ${r.reply ? `<div class="reply"><b>Ответ гостиницы:</b> ${esc(r.reply)}</div>` : ''}
    </article>`).join('');
}

function renderOthers(others) {
  document.getElementById('others').innerHTML = others.map(o => `
    <a class="card other" href="/room.html?id=${o.category_id}">
      <img src="${esc((o.photos || [])[0]?.url || '')}" alt="">
      <div><b>${esc(o.name)}</b><span>от ${money(o.price_from)} / сутки</span></div></a>`).join('');
}

/* ---------- проверка цены и бронирование ---------- */
async function checkPrice(form) {
  const params = formData(form);
  const data = await api('search', params);
  const r = data.results.find(x => x.category_id === cat.category_id);
  const box = document.getElementById('quote');
  box.hidden = false;
  if (!r) {
    lastQuote = null;
    box.innerHTML = '<p class="form-error">На эти даты номера этой категории заняты. Попробуйте другие даты.</p>';
    return;
  }
  lastQuote = { r, params };
  const disc = Number(r.discount) > 0;
  box.innerHTML = `
    <div class="q-row"><span>${plural(r.nights, 'ночь', 'ночи', 'ночей')}, ${plural(+params.guests, 'гость', 'гостя', 'гостей')}</span>
      <span>${money(r.total)}</span></div>
    ${disc ? `<div class="q-row disc"><span>${r.discount_source === 'loyalty' ? 'Скидка постоянного гостя' : 'Скидка по промокоду'} ${Number(r.promo_pct)}%</span><span>−${money(r.discount)}</span></div>` : ''}
    <div class="q-row total"><span>Итого</span><b>${money(r.total_after)}</b></div>
    <p class="${r.available <= 3 ? 'tag-few' : 'tag-free'}">${r.available <= 3 ? 'Осталось ' + plural(r.available, 'номер', 'номера', 'номеров') + '!' : 'Есть свободные номера'}</p>
    <button class="btn btn-gold btn-wide" type="button" id="bookNow">Забронировать</button>`;
  document.getElementById('bookNow').addEventListener('click', () =>
    Booking.open({ categoryId: cat.category_id, categoryName: r.category_name, params, total: r.total_after }));
}

document.addEventListener('DOMContentLoaded', async () => {
  const qs = new URLSearchParams(location.search);
  const id = qs.get('id');
  const form = document.getElementById('checkForm');
  const today = new Date();
  form.check_in.min = isoDate(today);
  form.check_in.value = qs.get('check_in') || isoDate(new Date(today.getTime() + 86400000));
  form.check_out.value = qs.get('check_out') || isoDate(new Date(today.getTime() + 3 * 86400000));
  form.promo.value = qs.get('promo') || '';
  form.check_in.addEventListener('change', () => {
    const ci = new Date(form.check_in.value);
    form.check_out.min = isoDate(new Date(ci.getTime() + 86400000));
    if (form.check_out.value <= form.check_in.value) form.check_out.value = form.check_out.min;
  });
  try {
    const [{ category, reviews, distribution, others }, infoRes] = await Promise.all([api('category', { id }), api('info')]);
    cat = category;
    photos = (cat.photos || []).length ? cat.photos : [{ url: '/static/img/hero.svg', caption: '' }];
    form.guests.innerHTML = Array.from({ length: cat.max_guests }, (_, i) =>
      `<option ${String(i + 1) === (qs.get('guests') || '2') ? 'selected' : ''}>${i + 1}</option>`).join('');
    renderPhotos();
    initLightbox();
    renderInfo(infoRes.info);
    renderReviews(reviews, distribution);
    renderOthers(others);
    if (qs.get('check_in')) checkPrice(form).catch(e => toast(e.error, true));
  } catch (e) {
    document.getElementById('roomPage').innerHTML =
      `<div class="card" style="margin:40px 0"><h2>Номер не найден</h2><p class="muted">${esc(e.error || '')}</p><a href="/">На главную</a></div>`;
    return;
  }
  form.addEventListener('submit', e => {
    e.preventDefault();
    const ok = validate(form, f => (f.check_out.value <= f.check_in.value ? { check_out: 'Выезд позже заезда' } : {}));
    if (!ok) return;
    submitting(form, () => checkPrice(form));
  });
});
