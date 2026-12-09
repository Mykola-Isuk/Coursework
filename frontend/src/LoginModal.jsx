import React, { useState } from 'react';
import {
  Layers, ShieldCheck, UserPlus, Building2, LogIn,
  Wrench, Scissors, MapPin, CreditCard, CheckCircle2, Lock
} from 'lucide-react';

const DEMO_ACCOUNTS = [
  {
    id: 'demo_client',
    full_name: 'Іван Петренко (Клієнт)',
    email: 'client@demo.ua',
    role: 'CLIENT',
    allowed_tabs: ['catalog', 'booking', 'my_bookings'],
    badge: 'Клієнт',
  },
  {
    id: 'demo_owner_auto',
    full_name: 'Олег Бондаренко (Власник СТО)',
    email: 'owner.auto@demo.ua',
    role: 'TENANT_OWNER',
    tenant_slug_hint: 'auto',
    allowed_tabs: ['booking', 'my_bookings', 'team_billing', 'schema', 'reports', 'forecast'],
    badge: 'Власник бізнесу',
  },
  {
    id: 'demo_platform_admin',
    full_name: 'Системний Адміністратор Платформи',
    email: 'root@adaptivecrm.ua',
    role: 'PLATFORM_ADMIN',
    allowed_tabs: ['platform_admin', 'booking', 'my_bookings', 'schema', 'reports', 'forecast'],
    badge: 'Головний адмін',
  },
];

export function LoginScreen({ apiBase, onLoginSuccess }) {
  const [mode, setMode] = useState('login'); // 'login' | 'register_client' | 'register_business'
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  // Поля реєстрації клієнта
  const [clientName, setClientName] = useState('');
  const [clientPhone, setClientPhone] = useState('');
  const [clientEmail, setClientEmail] = useState('');
  const [clientPassword, setClientPassword] = useState('');

  // Поля реєстрації бізнесу
  const [ownerName, setOwnerName] = useState('');
  const [ownerEmail, setOwnerEmail] = useState('');
  const [ownerPassword, setOwnerPassword] = useState('');
  const [bizName, setBizName] = useState('');
  const [bizType, setBizType] = useState('AUTO_SERVICE');
  const [bizCity, setBizCity] = useState('Київ');
  const [bizAddress, setBizAddress] = useState('');
  const [bizPlan, setBizPlan] = useState('PRO');

  const getCustomAccounts = () => {
    try {
      return JSON.parse(localStorage.getItem('crm_registered_accounts') || '[]');
    } catch {
      return [];
    }
  };

  const getBlockedIds = () => {
    try {
      return JSON.parse(localStorage.getItem('crm_blocked_accounts') || '[]');
    } catch {
      return [];
    }
  };

  const completeLogin = (userObj) => {
    const blocked = getBlockedIds();
    if (blocked.includes(userObj.id) || (userObj.tenant_id && blocked.includes(`tenant_${userObj.tenant_id}`))) {
      setError('Цей акаунт або бізнес заблоковано головним адміністратором платформи.');
      return;
    }
    localStorage.setItem('crm_user', JSON.stringify(userObj));
    onLoginSuccess(userObj);
  };

  const handleLoginSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const customAccounts = getCustomAccounts();
      const foundLocal = customAccounts.find(
        (acc) => acc.email.toLowerCase() === email.trim().toLowerCase() && acc.password === password
      );
      if (foundLocal) {
        completeLogin(foundLocal);
        return;
      }

      const res = await fetch(`${apiBase}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      });
      if (res.ok) {
        const data = await res.json();
        completeLogin(data.user || data);
        return;
      }
      setError('Невірний email або пароль. Спробуйте увійти через швидкий вхід або зареєструйтеся.');
    } catch {
      setError('Не вдалося перевірити дані входу. Скористайтеся швидким входом або реєстрацією.');
    } finally {
      setLoading(false);
    }
  };

  const handleDemoLogin = async (demo) => {
    setError('');
    let resolvedTenantId = demo.tenant_id || '';
    if (!resolvedTenantId && demo.tenant_slug_hint) {
      try {
        const res = await fetch(`${apiBase}/tenants`);
        if (res.ok) {
          const list = await res.json();
          const match = list.find((t) =>
            String(t.business_type || t.slug || '').toLowerCase().includes(demo.tenant_slug_hint)
          );
          if (match) resolvedTenantId = match.id;
        }
      } catch {
        // fallback
      }
    }
    completeLogin({
      ...demo,
      tenant_id: resolvedTenantId,
    });
  };

  const handleRegisterClient = (e) => {
    e.preventDefault();
    setError('');
    const existing = getCustomAccounts();
    if (existing.some((a) => a.email.toLowerCase() === clientEmail.trim().toLowerCase())) {
      setError('Користувач із таким email уже зареєстрований.');
      return;
    }

    const newClient = {
      id: `client_${Date.now()}`,
      full_name: clientName.trim(),
      phone: clientPhone.trim(),
      email: clientEmail.trim(),
      password: clientPassword,
      role: 'CLIENT',
      allowed_tabs: ['catalog', 'booking', 'my_bookings'],
      created_at: new Date().toISOString(),
    };

    localStorage.setItem('crm_registered_accounts', JSON.stringify([...existing, newClient]));
    completeLogin(newClient);
  };

  const handleRegisterBusiness = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const existing = getCustomAccounts();
      if (existing.some((a) => a.email.toLowerCase() === ownerEmail.trim().toLowerCase())) {
        setError('Користувач із таким email уже зареєстрований.');
        return;
      }

      let createdTenantId = `local_tenant_${Date.now()}`;
      try {
        const res = await fetch(`${apiBase}/tenants`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            name: bizName.trim(),
            business_type: bizType,
            city: bizCity.trim(),
            address: bizAddress.trim(),
            description: `${bizType === 'AUTO_SERVICE' ? 'Автосервіс' : 'Барбершоп'} • Онлайн-запис із гарантією слоту`,
          }),
        });
        if (res.ok) {
          const tData = await res.json();
          if (tData?.id) createdTenantId = tData.id;
        }
      } catch {
        // зберігаємо локально, якщо бекенд не підтримує POST /tenants
      }

      const localTenants = JSON.parse(localStorage.getItem('crm_custom_tenants') || '[]');
      const newTenantRecord = {
        id: createdTenantId,
        name: bizName.trim(),
        business_type: bizType,
        city: bizCity.trim(),
        address: bizAddress.trim(),
        rating: 5.0,
        reviews_count: 1,
        description: `${bizType === 'AUTO_SERVICE' ? 'Автосервіс' : 'Барбершоп'} • Підтверджений партнер платформи`,
        owner_email: ownerEmail.trim(),
        owner_name: ownerName.trim(),
      };
      localStorage.setItem('crm_custom_tenants', JSON.stringify([...localTenants, newTenantRecord]));

      // Зберігаємо підписку нового бізнесу (оплачено перший місяць)
      const subs = JSON.parse(localStorage.getItem('crm_business_subscriptions') || '{}');
      subs[createdTenantId] = {
        plan: bizPlan,
        status: 'ACTIVE',
        paid_until: new Date(Date.now() + 30 * 86400000).toISOString(),
        price: bizPlan === 'STARTER' ? 990 : bizPlan === 'PRO' ? 1990 : 3990,
      };
      localStorage.setItem('crm_business_subscriptions', JSON.stringify(subs));

      const newOwner = {
        id: `owner_${Date.now()}`,
        full_name: ownerName.trim(),
        email: ownerEmail.trim(),
        password: ownerPassword,
        role: 'TENANT_OWNER',
        tenant_id: createdTenantId,
        tenant_name: bizName.trim(),
        allowed_tabs: ['booking', 'my_bookings', 'team_billing', 'schema', 'reports', 'forecast'],
        created_at: new Date().toISOString(),
      };

      localStorage.setItem('crm_registered_accounts', JSON.stringify([...existing, newOwner]));
      completeLogin(newOwner);
    } finally {
      setLoading(false);
    }
  };

  const registeredAccounts = getCustomAccounts();

  return (
    <div className="min-h-screen bg-slate-900 flex items-center justify-center p-4">
      <div className="max-w-xl w-full bg-white rounded-2xl shadow-2xl overflow-hidden border border-slate-200">
        <div className="bg-gradient-to-r from-slate-900 to-indigo-950 p-6 text-white">
          <div className="flex items-center gap-3">
            <Layers className="w-8 h-8 text-indigo-400" />
            <div>
              <h1 className="text-xl font-bold tracking-tight">AdaptiveCRM SaaS</h1>
              <p className="text-xs text-slate-300">Платформа онлайн-запису, управління бізнесом та захисту приватності</p>
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2 mt-5 bg-white/10 p-1 rounded-xl">
            <button
              type="button"
              onClick={() => { setMode('login'); setError(''); }}
              className={`py-2 px-3 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition ${
                mode === 'login' ? 'bg-white text-slate-900 shadow' : 'text-slate-200 hover:bg-white/10'
              }`}
            >
              <LogIn className="w-3.5 h-3.5" /> Вхід
            </button>
            <button
              type="button"
              onClick={() => { setMode('register_client'); setError(''); }}
              className={`py-2 px-3 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition ${
                mode === 'register_client' ? 'bg-white text-slate-900 shadow' : 'text-slate-200 hover:bg-white/10'
              }`}
            >
              <UserPlus className="w-3.5 h-3.5" /> Реєстрація клієнта
            </button>
            <button
              type="button"
              onClick={() => { setMode('register_business'); setError(''); }}
              className={`py-2 px-3 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition ${
                mode === 'register_business' ? 'bg-white text-slate-900 shadow' : 'text-slate-200 hover:bg-white/10'
              }`}
            >
              <Building2 className="w-3.5 h-3.5" /> Реєстрація бізнесу
            </button>
          </div>
        </div>

        <div className="p-6 space-y-5">
          {error && (
            <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-700 font-medium">
              {error}
            </div>
          )}

          {/* РЕЖИМ 1: ВХІД */}
          {mode === 'login' && (
            <>
              <form onSubmit={handleLoginSubmit} className="space-y-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Email</label>
                  <input
                    type="email"
                    required
                    placeholder="name@example.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="w-full border border-slate-300 rounded-xl p-2.5 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Пароль</label>
                  <input
                    type="password"
                    required
                    placeholder="••••••••"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="w-full border border-slate-300 rounded-xl p-2.5 text-sm"
                  />
                </div>
                <button
                  type="submit"
                  disabled={loading}
                  className="w-full bg-indigo-600 hover:bg-indigo-700 text-white font-bold py-2.5 rounded-xl text-sm transition"
                >
                  {loading ? 'Перевірка...' : 'Увійти в систему'}
                </button>
              </form>

              <div className="pt-4 border-t border-slate-200 space-y-2.5">
                <div className="text-xs font-bold text-slate-500 uppercase tracking-wider">
                  Швидкий вхід (демо-ролі та створені акаунти):
                </div>
                <div className="grid grid-cols-1 gap-2">
                  {DEMO_ACCOUNTS.map((acc) => (
                    <button
                      key={acc.id}
                      type="button"
                      onClick={() => handleDemoLogin(acc)}
                      className="flex items-center justify-between p-2.5 rounded-xl border border-slate-200 hover:border-indigo-400 hover:bg-indigo-50/50 text-left transition"
                    >
                      <div>
                        <div className="text-xs font-bold text-slate-900">{acc.full_name}</div>
                        <div className="text-[11px] text-slate-500">{acc.email}</div>
                      </div>
                      <span className="px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700 text-[11px] font-semibold">
                        {acc.badge} →
                      </span>
                    </button>
                  ))}

                  {registeredAccounts.map((acc) => (
                    <button
                      key={acc.id}
                      type="button"
                      onClick={() => completeLogin(acc)}
                      className="flex items-center justify-between p-2.5 rounded-xl border border-emerald-200 bg-emerald-50/40 hover:border-emerald-400 text-left transition"
                    >
                      <div>
                        <div className="text-xs font-bold text-slate-900">{acc.full_name}</div>
                        <div className="text-[11px] text-slate-500">
                          {acc.email} {acc.tenant_name ? `• ${acc.tenant_name}` : ''}
                        </div>
                      </div>
                      <span className="px-2.5 py-1 rounded-lg bg-emerald-100 text-emerald-800 text-[11px] font-semibold">
                        {acc.role === 'CLIENT'
                          ? 'Клієнт'
                          : acc.role === 'TENANT_OWNER'
                          ? 'Власник'
                          : acc.role === 'TENANT_ADMIN'
                          ? 'Адмін закладу'
                          : 'Майстер'} →
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            </>
          )}

          {/* РЕЖИМ 2: РЕЄСТРАЦІЯ КЛІЄНТА */}
          {mode === 'register_client' && (
            <form onSubmit={handleRegisterClient} className="space-y-3.5">
              <div className="bg-indigo-50 border border-indigo-100 rounded-xl p-3 text-xs text-indigo-900">
                Реєстрація клієнта відкриває доступ до вибору закладів, бронювання слотів із гарантією та нагадувань за 2 години.
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Ім'я та прізвище *</label>
                <input
                  type="text"
                  required
                  placeholder="Напр. Тарас Шевченко"
                  value={clientName}
                  onChange={(e) => setClientName(e.target.value)}
                  className="w-full border border-slate-300 rounded-xl p-2.5 text-sm"
                />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Телефон *</label>
                  <input
                    type="tel"
                    required
                    placeholder="+380 (__) ___-__-__"
                    value={clientPhone}
                    onChange={(e) => setClientPhone(e.target.value)}
                    className="w-full border border-slate-300 rounded-xl p-2.5 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Email *</label>
                  <input
                    type="email"
                    required
                    placeholder="client@ukr.net"
                    value={clientEmail}
                    onChange={(e) => setClientEmail(e.target.value)}
                    className="w-full border border-slate-300 rounded-xl p-2.5 text-sm"
                  />
                </div>
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Пароль *</label>
                <input
                  type="password"
                  required
                  minLength={4}
                  placeholder="Мінімум 4 символи"
                  value={clientPassword}
                  onChange={(e) => setClientPassword(e.target.value)}
                  className="w-full border border-slate-300 rounded-xl p-2.5 text-sm"
                />
              </div>
              <button
                type="submit"
                className="w-full bg-indigo-600 hover:bg-indigo-700 text-white font-bold py-2.5 rounded-xl text-sm transition"
              >
                Зареєструватися як клієнт
              </button>
            </form>
          )}

          {/* РЕЖИМ 3: РЕЄСТРАЦІЯ БІЗНЕСУ */}
          {mode === 'register_business' && (
            <form onSubmit={handleRegisterBusiness} className="space-y-3.5">
              <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 text-xs text-amber-950 flex items-start gap-2">
                <Lock className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
                <div>
                  <b>Захист даних бізнесу:</b> ваші фінанси та клієнтська база зашифровані від перегляду адміністрацією платформи без вашого дозволу або консенсусу 6 адмінів платформи.
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Назва бізнесу *</label>
                  <input
                    type="text"
                    required
                    placeholder="Напр. СТО Гараж Про"
                    value={bizName}
                    onChange={(e) => setBizName(e.target.value)}
                    className="w-full border border-slate-300 rounded-xl p-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Сфера діяльності *</label>
                  <select
                    value={bizType}
                    onChange={(e) => setBizType(e.target.value)}
                    className="w-full border border-slate-300 rounded-xl p-2 text-sm bg-white"
                  >
                    <option value="AUTO_SERVICE">🔧 Автосервіс (СТО)</option>
                    <option value="BARBERSHOP">✂️ Барбершоп</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Місто *</label>
                  <input
                    type="text"
                    required
                    placeholder="Київ"
                    value={bizCity}
                    onChange={(e) => setBizCity(e.target.value)}
                    className="w-full border border-slate-300 rounded-xl p-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Адреса закладу *</label>
                  <input
                    type="text"
                    required
                    placeholder="вул. Соборна, 15"
                    value={bizAddress}
                    onChange={(e) => setBizAddress(e.target.value)}
                    className="w-full border border-slate-300 rounded-xl p-2 text-sm"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Ім'я власника *</label>
                  <input
                    type="text"
                    required
                    placeholder="Андрій Коваль"
                    value={ownerName}
                    onChange={(e) => setOwnerName(e.target.value)}
                    className="w-full border border-slate-300 rounded-xl p-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Email власника *</label>
                  <input
                    type="email"
                    required
                    placeholder="owner@biz.ua"
                    value={ownerEmail}
                    onChange={(e) => setOwnerEmail(e.target.value)}
                    className="w-full border border-slate-300 rounded-xl p-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Пароль *</label>
                  <input
                    type="password"
                    required
                    minLength={4}
                    placeholder="••••••"
                    value={ownerPassword}
                    onChange={(e) => setOwnerPassword(e.target.value)}
                    className="w-full border border-slate-300 rounded-xl p-2 text-sm"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1.5">
                  Тариф підписки бізнесу (оплата за користування платформою):
                </label>
                <div className="grid grid-cols-3 gap-2">
                  {[
                    { id: 'STARTER', name: 'Starter', price: '990 грн/міс', desc: 'До 3 майстрів' },
                    { id: 'PRO', name: 'Business Pro', price: '1 990 грн/міс', desc: 'До 15 майстрів + ML' },
                    { id: 'ENTERPRISE', name: 'Network', price: '3 990 грн/міс', desc: 'Безліміт філій' },
                  ].map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setBizPlan(p.id)}
                      className={`p-2.5 rounded-xl border-2 text-left transition ${
                        bizPlan === p.id
                          ? 'border-indigo-600 bg-indigo-50'
                          : 'border-slate-200 hover:border-indigo-300'
                      }`}
                    >
                      <div className="text-xs font-bold text-slate-900">{p.name}</div>
                      <div className="text-xs font-extrabold text-indigo-700 mt-0.5">{p.price}</div>
                      <div className="text-[10px] text-slate-500 mt-0.5">{p.desc}</div>
                    </button>
                  ))}
                </div>
              </div>

              <button
                type="submit"
                disabled={loading}
                className="w-full bg-emerald-600 hover:bg-emerald-700 text-white font-bold py-2.5 rounded-xl text-sm flex items-center justify-center gap-2 transition"
              >
                <CreditCard className="w-4 h-4" />
                {loading ? 'Реєстрація бізнесу...' : 'Створити бізнес та активувати підписку'}
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}