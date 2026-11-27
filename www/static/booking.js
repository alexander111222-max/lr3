/* Окно онлайн-бронирования — общий модуль для главной страницы и страницы номера.
   Шаги: вход/регистрация (если гость не вошёл) → данные гостя → бронь создана → оплата. */
'use strict';

const Booking = (() => {
  let account = null;
  let pending = null;   // {categoryId, categoryName, params, total}

  const DIALOG = `
<dialog class="dialog" id="bookDialog">
  <div id="bookAuth" hidden>
    <button class="dialog-close" type="button" data-close aria-label="Закрыть">×</button>
    <h3>Войдите, чтобы забронировать</h3>
    <p class="muted">Бронирование и оплата доступны только зарегистрированным гостям. Все ваши брони будут в личном кабинете.</p>
    <div class="tabs" role="tablist">
      <button type="button" class="tab active" data-tab="login">Вход</button>
      <button type="button" class="tab" data-tab="register">Регистрация</button>
    </div>
    <form class="form" id="dlgLogin" data-pane="login" novalidate>
      <label>E-mail<input name="email" type="email" required autocomplete="username"></label>
      <label>Пароль<input name="password" type="password" required autocomplete="current-password"></label>
      <p class="form-error" data-error-for="form"></p>
      <button class="btn btn-dark btn-wide" type="submit">Войти и продолжить</button>
    </form>
    <form class="form" id="dlgRegister" data-pane="register" hidden novalidate>
      <label>Фамилия и имя<input name="full_name" required minlength="2" maxlength="150" autocomplete="name"></label>
      <label>E-mail<input name="email" type="email" required autocomplete="email"></label>
      <label>Телефон<input name="phone" type="tel" placeholder="+79111234567" autocomplete="tel"></label>
      <label>Пароль (не менее 8 символов, буквы и цифры)<input name="password" type="password" required minlength="8" autocomplete="new-password"></label>
      <p class="form-error" data-error-for="form"></p>
      <button class="btn btn-dark btn-wide" type="submit">Зарегистрироваться и продолжить</button>
    </form>
  </div>
  <form class="form" id="bookForm" novalidate>
    <button class="dialog-close" type="button" data-close aria-label="Закрыть">×</button>
    <h3>Бронирование: <span id="bookCategory"></span></h3>
    <div class="summary" id="bookSummary"></div>
    <input type="hidden" name="category_id"><input type="hidden" name="check_in"><input type="hidden" name="check_out">
    <input type="hidden" name="guests"><input type="hidden" name="promo">
    <fieldset><legend>Данные основного гостя (как в документе)</legend>
      <div class="grid3">
        <label>Фамилия<input name="last_name" required maxlength="60" autocomplete="family-name"></label>
        <label>Имя<input name="first_name" required maxlength="60" autocomplete="given-name"></label>
        <label>Отчество<input name="middle_name" maxlength="60" autocomplete="additional-name"></label>
        <label>Дата рождения<input name="birth_date" type="date" required></label>
        <label>Документ
          <select name="doc_type"><option value="passport_rf">Паспорт РФ</option>
            <option value="foreign_passport">Иностранный паспорт</option><option value="other">Иной документ</option></select>
        </label>
        <label>Серия и номер<input name="doc_number" required maxlength="20" placeholder="4010 123456"></label>
        <label>Телефон<input name="phone" type="tel" required maxlength="20" placeholder="+79111234567" autocomplete="tel"></label>
        <label>E-mail<input name="email" type="email" required maxlength="120" autocomplete="email"></label>
      </div>
      <label>Пожелания<textarea name="wishes" maxlength="500" rows="2" placeholder="Поздний заезд, номер для некурящих…"></textarea></label>
      <label class="check"><input type="checkbox" name="agree" value="1" required> Согласен на обработку персональных данных</label>
    </fieldset>
    <p class="form-error" data-error-for="form"></p>
    <button class="btn btn-gold btn-wide" type="submit">Забронировать</button>
  </form>
  <div class="done" id="bookDone" hidden>
    <button class="dialog-close" type="button" data-close aria-label="Закрыть">×</button>
    <div class="done-icon">✓</div>
    <h3>Бронирование создано</h3>
    <p>Номер брони: <b class="code" id="doneCode"></b></p>
    <p class="muted" id="doneInfo"></p>
    <div class="actions">
      <button class="btn btn-gold" type="button" id="payNow">Оплатить онлайн</button>
      <a class="btn btn-ghost-dark" id="manageLink" href="/account.html">Мои бронирования</a>
    </div>
    <p class="muted small">Демонстрационный платёжный шлюз: реквизиты карты не запрашиваются и не хранятся.</p>
  </div>
</dialog>`;

  const $ = id => document.getElementById(id);

  async function refreshAccount() {
    try { account = (await api('me')).account; } catch (e) { account = null; }
    const link = $('accountLink');
    if (link) {
      link.textContent = account ? account.full_name.split(' ')[0] + ' · кабинет' : 'Войти';
      let out = $('logoutLink');
      if (account && !out) {           // кнопка выхода в шапке для вошедшего гостя
        out = document.createElement('button');
        out.type = 'button';
        out.id = 'logoutLink';
        out.className = 'btn btn-ghost btn-out';
        out.textContent = 'Выйти';
        out.addEventListener('click', async () => {
          await api('logout', {}, 'POST');
          toast('Вы вышли из личного кабинета');
          await refreshAccount();
        });
        link.after(out);
      }
      if (out) out.hidden = !account;
    }
    return account;
  }

  function step(name) {
    $('bookAuth').hidden = name !== 'auth';
    $('bookForm').hidden = name !== 'form';
    $('bookDone').hidden = name !== 'done';
  }

  function prefill(form) {
    if (!account) return;
    const parts = account.full_name.trim().split(/\s+/);
    if (!form.last_name.value && parts[0]) form.last_name.value = parts[0];
    if (!form.first_name.value && parts[1]) form.first_name.value = parts[1];
    if (!form.email.value) form.email.value = account.email;
    if (!form.phone.value && account.phone) form.phone.value = account.phone;
  }

  /** Открыть окно бронирования. opts: {categoryId, categoryName, params: {check_in, check_out, guests, promo}, total} */
  async function open(opts) {
    pending = opts;
    const dlg = $('bookDialog');
    await refreshAccount();
    if (!account) {                      // без входа бронирование недоступно
      step('auth');
      if (!dlg.open) dlg.showModal();
      return;
    }
    const form = $('bookForm'), p = opts.params;
    step('form');
    clearErrors(form);
    prefill(form);
    $('bookCategory').textContent = opts.categoryName;
    $('bookSummary').innerHTML =
      `<span>Заезд <b>${fmtDate(p.check_in)}</b></span><span>Выезд <b>${fmtDate(p.check_out)}</b></span>` +
      `<span>Гостей <b>${esc(p.guests)}</b></span><span>Итого <b>${money(opts.total)}</b></span>`;
    for (const k of ['check_in', 'check_out', 'guests', 'promo']) form.elements[k].value = p[k] || '';
    form.elements.category_id.value = opts.categoryId;
    if (!dlg.open) dlg.showModal();
  }

  function init() {
    if (!$('bookDialog')) document.body.insertAdjacentHTML('beforeend', DIALOG);
    const dlg = $('bookDialog'), bf = $('bookForm'), done = $('bookDone');
    const maxBirth = new Date(); maxBirth.setFullYear(maxBirth.getFullYear() - 14);
    bf.birth_date.max = isoDate(maxBirth);
    dlg.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', () => dlg.close()));

    dlg.querySelectorAll('#bookAuth .tab').forEach(t => t.addEventListener('click', () => {
      dlg.querySelectorAll('#bookAuth .tab').forEach(x => x.classList.toggle('active', x === t));
      dlg.querySelectorAll('#bookAuth [data-pane]').forEach(f => (f.hidden = f.dataset.pane !== t.dataset.tab));
    }));
    const pwdRule = f => (/\d/.test(f.password.value) && /[A-Za-zА-Яа-я]/.test(f.password.value)) ? {} : { password: 'Нужны буквы и цифры' };
    for (const [id, action, extra] of [['dlgLogin', 'login', null], ['dlgRegister', 'register', pwdRule]]) {
      const f = $(id);
      f.addEventListener('submit', e => {
        e.preventDefault();
        if (!validate(f, extra)) return;
        submitting(f, async () => {
          const r = await api(action, formData(f), 'POST');
          toast(r.message);
          f.reset();
          if (pending) await open(pending); else await refreshAccount();
        });
      });
    }

    bf.addEventListener('submit', e => {
      e.preventDefault();
      const ok = validate(bf, f => {
        const d = f.doc_number.value.replace(/\s/g, '');
        return (f.doc_type.value === 'passport_rf' && d && !/^\d{10}$/.test(d)) ? { doc_number: '10 цифр: серия и номер' } : {};
      });
      if (!ok) return;
      submitting(bf, async () => {
        const { booking: b } = await api('book', formData(bf), 'POST');
        step('done');
        $('doneCode').textContent = b.public_code;
        done.querySelector('h3').textContent = 'Бронирование создано';
        done.querySelector('.done-icon').classList.remove('paid');
        $('doneInfo').innerHTML =
          `Бронь подтверждается после оплаты первых суток (<b>${money(b.first_night)}</b>) в течение 60 минут. ` +
          `Сумма к оплате онлайн: <b>${money(b.total)}</b>.`;
        const pay = $('payNow');
        pay.disabled = false;
        pay.textContent = 'Оплатить онлайн';
        $('manageLink').href = '/account.html?code=' + b.public_code;
        done.dataset.code = b.public_code;
        toast('Бронирование ' + b.public_code + ' создано');
      });
    });

    $('payNow').addEventListener('click', async e => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = 'Проводим оплату…';
      try {
        const r = await api('pay', { code: done.dataset.code }, 'POST');
        const { booking: b } = await api('booking', { code: done.dataset.code });
        done.querySelector('h3').textContent = 'Бронирование подтверждено';
        $('doneInfo').innerHTML =
          `Оплачено <b>${money(r.amount)}</b>. Статус брони: <b>${esc(b.status_ru)}</b>.<br>` +
          `Ждём вас ${fmtDate(b.check_in)} после 14:00. Подтверждение отправлено на ${esc(account ? account.email : '')}.`;
        done.querySelector('.done-icon').classList.add('paid');
        btn.textContent = 'Оплачено ✓';
        toast(r.message);
      } catch (err) {
        toast(err.error, true);
        btn.textContent = 'Оплатить онлайн';
        btn.disabled = false;
      }
    });
    refreshAccount();
  }

  document.addEventListener('DOMContentLoaded', init);
  return { open, refreshAccount };
})();
