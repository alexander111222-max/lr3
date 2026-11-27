/* Главная страница: каталог, поиск, онлайн-бронирование, отзывы, новости, FAQ, обратная связь. */
'use strict';

let catalog = [];
let lastSearch = null;
let account = null;      // вошедший гость (null — не вошёл)
let pendingCategory = null;

async function refreshAccount() {
  try { account = (await api('me')).account; } catch (e) { account = null; }
  const link = document.getElementById('accountLink');
  link.textContent = account ? account.full_name.split(' ')[0] + ' · кабинет' : 'Войти';
  return account;
}

function showBookingStep(needAuth) {
  document.getElementById('bookAuth').hidden = !needAuth;
  document.getElementById('bookForm').hidden = needAuth;
  document.getElementById('bookDone').hidden = true;
}

function prefillFromAccount(form) {
  if (!account) return;
  const parts = account.full_name.trim().split(/\s+/);
  if (!form.last_name.value && parts[0]) form.last_name.value = parts[0];
  if (!form.first_name.value && parts[1]) form.first_name.value = parts[1];
  if (!form.email.value) form.email.value = account.email;
  if (!form.phone.value && account.phone) form.phone.value = account.phone;
}

function gallery(photos, rating) {
  const imgs = (photos || []).map((p, i) =>
    `<img src="${esc(p.url)}" alt="${esc(p.caption || '')}" class="${i ? '' : 'on'}">`).join('');
  const dots = (photos || []).length > 1
    ? `<div class="dots">${photos.map((_, i) => `<button type="button" class="${i ? '' : 'on'}" data-i="${i}" aria-label="Фото ${i + 1}"></button>`).join('')}</div>` : '';
  const r = rating ? `<span class="badge-rating">★ ${rating}</span>` : '';
  return `<div class="gallery">${imgs}${dots}${r}</div>`;
}

function bindGalleries(root) {
  root.querySelectorAll('.gallery').forEach(g => {
    const imgs = g.querySelectorAll('img'), dots = g.querySelectorAll('.dots button');
    let cur = 0;
    const show = i => { imgs[cur].classList.remove('on'); dots[cur]?.classList.remove('on'); cur = i; imgs[cur].classList.add('on'); dots[cur]?.classList.add('on'); };
    dots.forEach(d => d.addEventListener('click', () => show(+d.dataset.i)));
    if (imgs.length > 1) g.addEventListener('mouseenter', () => show((cur + 1) % imgs.length));
  });
}

function renderCatalog() {
  const box = document.getElementById('catalog');
  box.innerHTML = catalog.map(c => `
    <article class="card room">
      ${gallery(c.photos, c.rating)}
      <div class="room-body">
        <h3>${esc(c.name)}</h3>
        <div class="room-meta"><span>до ${plural(c.max_guests, 'гостя', 'гостей', 'гостей')}</span><span>${esc(c.area_m2)} м²</span></div>
        <p class="muted">${esc(c.description)}</p>
        <div class="chips">${(c.amenities || []).map(a => `<span class="chip">${esc(a.name)}</span>`).join('')}</div>
        <div class="price"><div><small>от</small> <b>${money(c.price_from)}</b><small> / сутки</small></div>
          <button class="btn btn-dark" type="button" data-pick="${c.category_id}">Выбрать даты</button></div>
      </div>
    </article>`).join('');
  bindGalleries(box);
  box.querySelectorAll('[data-pick]').forEach(b => b.addEventListener('click', () => {
    document.querySelector('#searchForm [name=check_in]').focus();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }));
}

function renderResults(data, params) {
  const sec = document.getElementById('results');
  const list = document.getElementById('resultsList');
  sec.hidden = false;
  document.getElementById('resultsInfo').textContent =
    `${fmtDate(params.check_in)} — ${fmtDate(params.check_out)}, ${plural(data.nights, 'ночь', 'ночи', 'ночей')}, ` +
    `${plural(+params.guests, 'гость', 'гостя', 'гостей')}` + (params.promo ? `, промокод ${params.promo.toUpperCase()}` : '');
  if (!data.results.length) {
    list.innerHTML = '<div class="card"><h3>Свободных номеров нет</h3><p class="muted">Попробуйте изменить даты или число гостей.</p></div>';
  } else {
    list.innerHTML = data.results.map(r => {
      const c = catalog.find(x => x.category_id === r.category_id) || {};
      const disc = Number(r.discount) > 0;
      return `<article class="card room">
        ${gallery(c.photos, c.rating)}
        <div class="room-body">
          <h3>${esc(r.category_name)}</h3>
          <span class="${r.available <= 3 ? 'tag-few' : 'tag-free'}">${r.available <= 3 ? 'Осталось ' + plural(r.available, 'номер', 'номера', 'номеров') : 'Есть свободные номера'}</span>
          <div class="chips">${(c.amenities || []).slice(0, 5).map(a => `<span class="chip">${esc(a.name)}</span>`).join('')}</div>
          <p class="muted small">${esc(c.policy_text || '')}</p>
          <div class="price"><div>${disc ? `<s>${money(r.total)}</s>` : ''}<b>${money(r.total_after)}</b><br><small>за ${plural(r.nights, 'ночь', 'ночи', 'ночей')}${disc ? `, скидка ${r.promo_pct}%` : ''}</small></div>
            <button class="btn btn-gold" type="button" data-book="${r.category_id}">Забронировать</button></div>
        </div></article>`;
    }).join('');
    bindGalleries(list);
    list.querySelectorAll('[data-book]').forEach(b => b.addEventListener('click', () => openBooking(+b.dataset.book)));
  }
  sec.scrollIntoView({ behavior: 'smooth' });
}

async function openBooking(categoryId) {
  pendingCategory = categoryId;
  await refreshAccount();
  if (!account) {                       // без входа бронирование недоступно
    showBookingStep(true);
    const d = document.getElementById('bookDialog');
    if (!d.open) d.showModal();
    return;
  }
  const r = lastSearch.data.results.find(x => x.category_id === categoryId);
  const p = lastSearch.params;
  const dlg = document.getElementById('bookDialog');
  const form = document.getElementById('bookForm');
  showBookingStep(false);
  clearErrors(form);
  prefillFromAccount(form);
  document.getElementById('bookCategory').textContent = r.category_name;
  document.getElementById('bookSummary').innerHTML =
    `<span>Заезд <b>${fmtDate(p.check_in)}</b></span><span>Выезд <b>${fmtDate(p.check_out)}</b></span>` +
    `<span>Гостей <b>${esc(p.guests)}</b></span><span>Итого <b>${money(r.total_after)}</b></span>`;
  for (const k of ['check_in', 'check_out', 'guests', 'promo']) form.elements[k].value = p[k] || '';
  form.elements.category_id.value = categoryId;
  if (!dlg.open) dlg.showModal();
}

async function loadReviews() {
  const { reviews, average } = await api('reviews');
  document.getElementById('avgRating').textContent = average ? average + ' / 5' : '—';
  document.getElementById('reviewsList').innerHTML = reviews.slice(0, 9).map(r => `
    <article class="card review">
      <div class="stars-ro">${'★'.repeat(r.rating)}${'☆'.repeat(5 - r.rating)}</div>
      <h3>${esc(r.title)}</h3><p>${esc(r.body)}</p>
      <div class="who">${esc(r.author)} · ${esc(r.category_name)} · ${fmtDate(r.created)}</div>
      ${r.reply ? `<div class="reply"><b>Ответ гостиницы:</b> ${esc(r.reply)}</div>` : ''}
    </article>`).join('') || '<p class="muted">Отзывов пока нет</p>';
}

async function loadNews() {
  const { news } = await api('news');
  document.getElementById('newsList').innerHTML = news.map(n => `
    <article class="card"><time>${fmtDate(n.published)}</time><h3>${esc(n.title)}</h3><p class="muted">${esc(n.body)}</p></article>`).join('');
}

async function loadFaq() {
  const { faq } = await api('faq');
  document.getElementById('faqList').innerHTML = faq.map(f =>
    `<details><summary>${esc(f.question)}</summary><p>${esc(f.answer)}</p></details>`).join('');
}

document.addEventListener('DOMContentLoaded', async () => {
  const sf = document.getElementById('searchForm');
  const today = new Date();
  sf.check_in.min = isoDate(today);
  sf.check_in.value = isoDate(new Date(today.getTime() + 86400000));
  sf.check_out.value = isoDate(new Date(today.getTime() + 3 * 86400000));
  sf.check_out.min = sf.check_in.value;
  sf.check_in.addEventListener('change', () => {
    const ci = new Date(sf.check_in.value);
    sf.check_out.min = isoDate(new Date(ci.getTime() + 86400000));
    if (sf.check_out.value <= sf.check_in.value) sf.check_out.value = sf.check_out.min;
  });
  const bf = document.getElementById('bookForm');
  const maxBirth = new Date(); maxBirth.setFullYear(maxBirth.getFullYear() - 14);
  bf.birth_date.max = isoDate(maxBirth);

  sf.addEventListener('submit', e => {
    e.preventDefault();
    const ok = validate(sf, f => {
      const errs = {};
      if (f.check_in.value && f.check_out.value && f.check_out.value <= f.check_in.value) errs.check_out = 'Выезд позже заезда';
      if (f.check_in.value < isoDate(new Date())) errs.check_in = 'Дата в прошлом';
      return errs;
    });
    if (!ok) return;
    const params = formData(sf);
    submitting(sf, async () => {
      const data = await api('search', params);
      lastSearch = { data, params };
      renderResults(data, params);
    });
  });

  bf.addEventListener('submit', e => {
    e.preventDefault();
    const ok = validate(bf, f => {
      const errs = {};
      const d = f.doc_number.value.replace(/\s/g, '');
      if (f.doc_type.value === 'passport_rf' && d && !/^\d{10}$/.test(d)) errs.doc_number = '10 цифр: серия и номер';
      return errs;
    });
    if (!ok) return;
    submitting(bf, async () => {
      const res = await api('book', formData(bf), 'POST');
      const b = res.booking;
      bf.hidden = true;
      const done = document.getElementById('bookDone');
      done.hidden = false;
      document.getElementById('doneCode').textContent = b.public_code;
      done.querySelector('h3').textContent = 'Бронирование создано';
      done.querySelector('.done-icon').classList.remove('paid');
      document.getElementById('doneInfo').innerHTML =
        `Сохраните номер — он нужен для управления бронью. Бронь подтверждается после оплаты первых суток ` +
        `(<b>${money(b.first_night)}</b>) в течение 60 минут. Сумма к оплате онлайн: <b>${money(b.total)}</b>.`;
      const payBtn = document.getElementById('payNow');
      payBtn.disabled = false;
      payBtn.textContent = 'Оплатить онлайн';
      document.getElementById('manageLink').href = '/account.html?code=' + b.public_code;
      done.dataset.code = b.public_code;
      done.dataset.contact = account ? account.email : bf.email.value.trim();
      toast('Бронирование ' + b.public_code + ' создано');
    });
  });

  document.getElementById('payNow').addEventListener('click', async e => {
    const done = document.getElementById('bookDone');
    e.target.disabled = true;
    e.target.textContent = 'Проводим оплату…';
    try {
      const r = await api('pay', { code: done.dataset.code }, 'POST');
      const { booking: b } = await api('booking', { code: done.dataset.code });
      done.querySelector('h3').textContent = 'Бронирование подтверждено';
      document.getElementById('doneInfo').innerHTML =
        `Оплачено <b>${money(r.amount)}</b>. Статус брони: <b>${esc(b.status_ru)}</b>.<br>` +
        `Ждём вас ${fmtDate(b.check_in)} после ${esc(document.querySelector('[data-info=checkin_time]')?.textContent || '14:00')}. ` +
        `Подтверждение отправлено на ${esc(done.dataset.contact)}.`;
      done.querySelector('.done-icon').classList.add('paid');
      e.target.textContent = 'Оплачено ✓';
      toast(r.message);
    } catch (err) {
      toast(err.error, true);
      e.target.textContent = 'Оплатить онлайн';
      e.target.disabled = false;
    }
  });
  document.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', () => document.getElementById('bookDialog').close()));

  // вход / регистрация внутри окна бронирования
  document.querySelectorAll('#bookAuth .tab').forEach(t => t.addEventListener('click', () => {
    document.querySelectorAll('#bookAuth .tab').forEach(x => x.classList.toggle('active', x === t));
    document.querySelectorAll('#bookAuth [data-pane]').forEach(f => (f.hidden = f.dataset.pane !== t.dataset.tab));
  }));
  const pwdRule = f => (/\d/.test(f.password.value) && /[A-Za-zА-Яа-я]/.test(f.password.value)) ? {} : { password: 'Нужны буквы и цифры' };
  for (const [id, action, extra] of [['dlgLogin', 'login', null], ['dlgRegister', 'register', pwdRule]]) {
    const f = document.getElementById(id);
    f.addEventListener('submit', e => {
      e.preventDefault();
      if (!validate(f, extra)) return;
      submitting(f, async () => {
        const r = await api(action, formData(f), 'POST');
        toast(r.message);
        f.reset();
        await refreshAccount();
        if (pendingCategory) await openBooking(pendingCategory);
      });
    });
  }

  const cf = document.getElementById('contactForm');
  cf.addEventListener('submit', e => {
    e.preventDefault();
    if (!validate(cf)) return;
    submitting(cf, async () => { const r = await api('contact', formData(cf), 'POST'); toast(r.message); cf.reset(); });
  });
  const nf = document.getElementById('subscribeForm');
  nf.addEventListener('submit', e => {
    e.preventDefault();
    if (!validate(nf)) return;
    submitting(nf, async () => { const r = await api('subscribe', formData(nf), 'POST'); toast(r.message); nf.reset(); });
  });

  refreshAccount();
  try {
    catalog = (await api('catalog')).categories;
    renderCatalog();
  } catch (e) { document.getElementById('catalog').innerHTML = `<p class="form-error">${esc(e.error)}</p>`; }
  loadReviews().catch(() => {});
  loadNews().catch(() => {});
  loadFaq().catch(() => {});
});
