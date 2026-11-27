/* Личный кабинет гостя и управление бронированием. */
'use strict';

let current = null;   // {code, contact}

async function showBooking(code, contact) {
  const { booking: b } = await api('booking', { code, contact });
  current = { code, contact };
  const card = document.getElementById('bookingCard');
  card.hidden = false;
  document.getElementById('bCode').textContent = b.public_code;
  const st = document.getElementById('bStatus');
  st.textContent = b.status_ru;
  st.className = 'status st-' + b.status;
  document.getElementById('bInfo').innerHTML = [
    ['Категория', esc(b.category_name)], ['Гость', esc(b.guest_name)],
    ['Заезд', fmtDate(b.check_in)], ['Выезд', fmtDate(b.check_out)],
    ['Ночей / гостей', `${b.nights} / ${b.guests_count}`], ['Сумма', money(b.total)],
    ['Оплачено', money(b.paid)], ['К оплате', money(Math.max(b.balance, 0))],
  ].map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join('');
  document.getElementById('bPay').hidden = !b.can_pay;
  document.getElementById('bCancel').hidden = !b.can_cancel;
  const until = new Date(b.free_cancel_until);
  document.getElementById('bHint').textContent = b.can_cancel
    ? (until > new Date() ? `Бесплатная отмена до ${until.toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' })}.`
                          : 'Срок бесплатной отмены истёк: при отмене удерживается стоимость первых суток.')
      + (b.status === 'created' ? ' Неоплаченная бронь аннулируется через 60 минут после создания.' : '')
    : (b.has_review ? 'Спасибо за отзыв!' : '');
  document.getElementById('reviewForm').hidden = !b.can_review;
  card.scrollIntoView({ behavior: 'smooth' });
}

async function loadProfile() {
  const { account } = await api('me');
  document.getElementById('guestAuth').hidden = !!account;
  document.getElementById('guestProfile').hidden = !account;
  if (!account) return;
  document.getElementById('profName').textContent = account.full_name;
  document.getElementById('profMail').textContent = account.email;
  document.getElementById('profLoyalty').textContent =
    { regular: 'Гость', frequent: 'Постоянный гость · скидка 10%', corporate: 'Корпоративный клиент · скидка 5%' }[account.loyalty];
  document.getElementById('profPoints').textContent = account.points;
  const { bookings } = await api('my_bookings');
  const box = document.getElementById('myBookings');
  box.innerHTML = bookings.map(b => `
    <button type="button" class="list-item" data-code="${esc(b.public_code)}">
      <span><b class="code">${esc(b.public_code)}</b><br><small class="muted">${esc(b.category_name)}, ${fmtDate(b.check_in)} — ${fmtDate(b.check_out)}</small></span>
      <span class="status st-${esc(b.status)}">${esc(b.status_ru)}</span>
    </button>`).join('') || '<p class="muted">Бронирований пока нет. <a href="/">Найти номер</a></p>';
  box.querySelectorAll('[data-code]').forEach(el => el.addEventListener('click',
    () => showBooking(el.dataset.code, '').catch(e => toast(e.error, true))));
}

document.addEventListener('DOMContentLoaded', () => {
  const ff = document.getElementById('findForm');
  const qs = new URLSearchParams(location.search);
  if (qs.get('code')) ff.code.value = qs.get('code');

  ff.addEventListener('submit', e => {
    e.preventDefault();
    if (!validate(ff)) return;
    submitting(ff, () => showBooking(ff.code.value.trim().toUpperCase(), ff.contact.value.trim()));
  });

  document.querySelectorAll('.tab').forEach(t => t.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach(x => x.classList.toggle('active', x === t));
    document.querySelectorAll('[data-pane]').forEach(p => (p.hidden = p.dataset.pane !== t.dataset.tab));
  }));

  const lf = document.getElementById('loginForm');
  lf.addEventListener('submit', e => {
    e.preventDefault();
    if (!validate(lf)) return;
    submitting(lf, async () => { const r = await api('login', formData(lf), 'POST'); toast(r.message); await loadProfile(); });
  });
  const rf = document.getElementById('registerForm');
  rf.addEventListener('submit', e => {
    e.preventDefault();
    if (!validate(rf, f => (/\d/.test(f.password.value) && /[A-Za-zА-Яа-я]/.test(f.password.value)) ? {} : { password: 'Нужны буквы и цифры' })) return;
    submitting(rf, async () => { const r = await api('register', formData(rf), 'POST'); toast(r.message); await loadProfile(); });
  });
  document.getElementById('logoutBtn').addEventListener('click', async () => {
    await api('logout', {}, 'POST'); toast('Вы вышли'); loadProfile();
  });

  document.getElementById('bPay').addEventListener('click', async e => {
    e.target.disabled = true;
    try { const r = await api('pay', current, 'POST'); toast(r.message); await showBooking(current.code, current.contact); loadProfile(); }
    catch (err) { toast(err.error, true); } finally { e.target.disabled = false; }
  });
  document.getElementById('bCancel').addEventListener('click', async e => {
    if (!confirm('Отменить бронирование? Действие необратимо.')) return;
    e.target.disabled = true;
    try { const r = await api('cancel', current, 'POST'); toast(r.message); await showBooking(current.code, current.contact); loadProfile(); }
    catch (err) { toast(err.error, true); } finally { e.target.disabled = false; }
  });

  const stars = document.querySelectorAll('#stars button');
  const rv = document.getElementById('reviewForm');
  const paint = v => stars.forEach(s => s.classList.toggle('on', +s.dataset.v <= v));
  stars.forEach(s => {
    s.addEventListener('click', () => { rv.rating.value = s.dataset.v; paint(+s.dataset.v); });
    s.addEventListener('mouseenter', () => paint(+s.dataset.v));
  });
  document.getElementById('stars').addEventListener('mouseleave', () => paint(+rv.rating.value));
  paint(5);
  rv.addEventListener('submit', e => {
    e.preventDefault();
    if (!validate(rv)) return;
    submitting(rv, async () => {
      const r = await api('review', { ...current, ...formData(rv) }, 'POST');
      toast(r.message); rv.hidden = true;
    });
  });

  loadProfile().catch(() => {});
});
