/* Личный кабинет гостя: вход/регистрация, свои бронирования, оплата, отмена, отзыв.
   Все действия с бронью доступны только вошедшему гостю и только для его броней. */
'use strict';

let current = null;   // номер выбранной брони
let me = null;        // данные учётной записи

function openProfileForm(open) {
  const f = document.getElementById('profileForm');
  f.hidden = !open;
  document.getElementById('editBtn').hidden = open;
  if (!open || !me) return;
  clearErrors(f);
  f.reset();
  f.full_name.value = me.full_name;
  f.phone.value = me.phone || '';
  f.email.value = me.email;
  f.full_name.focus();
}

async function showBooking(code) {
  const { booking: b } = await api('booking', { code });
  current = code;
  document.getElementById('bookingEmpty').hidden = true;
  document.getElementById('bookingBody').hidden = false;
  document.querySelectorAll('#myBookings .list-item').forEach(el => el.classList.toggle('active', el.dataset.code === code));
  document.getElementById('bCode').textContent = b.public_code;
  const st = document.getElementById('bStatus');
  st.textContent = b.status_ru;
  st.className = 'status st-' + b.status;
  document.getElementById('bInfo').innerHTML = [
    ['Категория', esc(b.category_name)], ['Гость', esc(b.guest_name)],
    ['Заезд', fmtDate(b.check_in)], ['Выезд', fmtDate(b.check_out)],
    ['Ночей / гостей', `${b.nights} / ${b.guests_count}`], ['Сумма', money(b.total)],
    ['Оплачено', money(b.paid)], ['К оплате', money(Math.max(b.balance, 0))],
    ...(Number(b.refunded) > 0 ? [['Возвращено', money(b.refunded)]] : []),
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
}

async function loadAccount() {
  const { account } = await api('me');
  document.getElementById('guestAuth').hidden = !!account;
  document.getElementById('guestArea').hidden = !account;
  me = account;
  if (!account) return null;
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
    () => showBooking(el.dataset.code).catch(e => toast(e.error, true))));
  return bookings;
}

async function afterLogin() {
  const bookings = await loadAccount();
  const code = new URLSearchParams(location.search).get('code');
  const pick = (bookings || []).find(b => b.public_code === code) || (bookings || [])[0];
  if (pick) await showBooking(pick.public_code).catch(e => toast(e.error, true));
}

document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.tab').forEach(t => t.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach(x => x.classList.toggle('active', x === t));
    document.querySelectorAll('[data-pane]').forEach(p => (p.hidden = p.dataset.pane !== t.dataset.tab));
  }));

  const lf = document.getElementById('loginForm');
  lf.addEventListener('submit', e => {
    e.preventDefault();
    if (!validate(lf)) return;
    submitting(lf, async () => { const r = await api('login', formData(lf), 'POST'); toast(r.message); lf.reset(); await afterLogin(); });
  });
  const rf = document.getElementById('registerForm');
  rf.addEventListener('submit', e => {
    e.preventDefault();
    if (!validate(rf, f => (/\d/.test(f.password.value) && /[A-Za-zА-Яа-я]/.test(f.password.value)) ? {} : { password: 'Нужны буквы и цифры' })) return;
    submitting(rf, async () => { const r = await api('register', formData(rf), 'POST'); toast(r.message); rf.reset(); await afterLogin(); });
  });
  // редактирование профиля
  const pf = document.getElementById('profileForm');
  document.getElementById('editBtn').addEventListener('click', () => openProfileForm(true));
  document.getElementById('editCancel').addEventListener('click', () => openProfileForm(false));
  pf.addEventListener('submit', e => {
    e.preventDefault();
    const ok = validate(pf, f => {
      const errs = {};
      const emailChanged = f.email.value.trim().toLowerCase() !== me.email;
      const np = f.new_password.value;
      if (np && !(/\d/.test(np) && /[A-Za-zА-Яа-я]/.test(np))) errs.new_password = 'Нужны буквы и цифры';
      if (np && np !== f.new_password2.value) errs.new_password2 = 'Пароли не совпадают';
      if ((emailChanged || np) && !f.current_password.value) errs.current_password = 'Введите текущий пароль';
      return errs;
    });
    if (!ok) return;
    submitting(pf, async () => {
      const r = await api('profile', formData(pf), 'POST');
      toast(r.message);
      openProfileForm(false);
      await loadAccount();
    });
  });

  document.getElementById('logoutBtn').addEventListener('click', async () => {
    await api('logout', {}, 'POST');
    current = null;
    document.getElementById('bookingEmpty').hidden = false;
    document.getElementById('bookingBody').hidden = true;
    toast('Вы вышли из личного кабинета');
    loadAccount();
  });

  document.getElementById('bPay').addEventListener('click', async e => {
    e.target.disabled = true;
    try { const r = await api('pay', { code: current }, 'POST'); toast(r.message); await loadAccount(); await showBooking(current); }
    catch (err) { toast(err.error, true); } finally { e.target.disabled = false; }
  });
  document.getElementById('bCancel').addEventListener('click', async e => {
    if (!confirm('Отменить бронирование? Действие необратимо.')) return;
    e.target.disabled = true;
    try { const r = await api('cancel', { code: current }, 'POST'); toast(r.message); await loadAccount(); await showBooking(current); }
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
      const r = await api('review', { code: current, ...formData(rv) }, 'POST');
      toast(r.message); rv.hidden = true;
    });
  });

  afterLogin().catch(() => {});
});
