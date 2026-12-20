import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  Bell,
  CalendarClock,
  CheckCheck,
  CreditCard,
  Database,
  Download,
  FileDown,
  FolderTree,
  Gift,
  HelpCircle,
  ImagePlus,
  Package,
  Paperclip,
  QrCode,
  RefreshCw,
  Settings as SettingsIcon,
  ShoppingCart,
  Star,
  Store,
  Tag,
  Trash2,
  Users,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { apiRequest, downloadAuthorizedFile, downloadSvgAsFile, svgToDataUrl } from '../services/api';

export const AdminDashboard = () => {
  const { user, notifyToast, lastOrderUpdateTick, refreshSettingsAndCategories } = useApp();
  const [tab, setTab] = useState('overview');

  const [dashboard, setDashboard] = useState(null);
  const [analytics, setAnalytics] = useState(null);
  const [categories, setCategories] = useState([]);
  const [products, setProducts] = useState([]);
  const [prodSearch, setProdSearch] = useState('');
  const [orders, setOrders] = useState([]);
  const [scheduledOrders, setScheduledOrders] = useState([]);
  const [riders, setRiders] = useState([]);
  const [customers, setCustomers] = useState([]);
  const [payments, setPayments] = useState([]);
  const [coupons, setCoupons] = useState([]);
  const [reviews, setReviews] = useState([]);
  const [supportConvs, setSupportConvs] = useState([]);
  const [activeConvId, setActiveConvId] = useState(null);
  const [supportMsgs, setSupportMsgs] = useState([]);
  const [supportReply, setSupportReply] = useState('');
  const [adminAttachment, setAdminAttachment] = useState(null);
  const [settingsForm, setSettingsForm] = useState(null);

  // Advanced Module States
  const [qrLogs, setQrLogs] = useState([]);
  const [qrGenForm, setQrGenForm] = useState({
    code_type: 'table',
    reference_id: 'table_1',
  });
  const [generatedQr, setGeneratedQr] = useState(null);

  const [banners, setBanners] = useState([]);
  const [bannerForm, setBannerForm] = useState({
    title: '',
    subtitle: '',
    badge_text: 'Limited Offer',
    cta_label: 'Explore Now',
    target_category_slug: 'all',
    start_date: '2025-01-01',
    end_date: '2028-12-31',
  });
  const [rotationInterval, setRotationInterval] = useState(8);
  const [dailySpecialIdsInput, setDailySpecialIdsInput] = useState('');

  const [broadcastForm, setBroadcastForm] = useState({ title: '', message: '', category: 'promo' });
  const [notifLogs, setNotifLogs] = useState([]);

  const [restaurants, setRestaurants] = useState([]);
  const [restForm, setRestForm] = useState({ name: '', cuisine: '', address: '', phone: '', tables_count: 6 });
  const [backupResult, setBackupResult] = useState(null);

  const [referralAnalytics, setReferralAnalytics] = useState({ referrals: [], shareStats: [] });

  // Forms
  const [catForm, setCatForm] = useState({ name: '', description: '' });
  const [prodForm, setProdForm] = useState({
    id: 0,
    name: '',
    category_id: 1,
    description: '',
    ingredients: '',
    price: 199,
    is_veg: true,
    stock: 25,
    prep_time_mins: 20,
    image_url: '',
  });
  const [couponForm, setCouponForm] = useState({
    code: '',
    description: '',
    discount_type: 'percentage',
    discount_value: 15,
    min_order_amount: 299,
    max_discount: 150,
  });

  const loadAll = useCallback(async () => {
    if (!user || user.role !== 'admin') return;
    try {
      const [
        dash,
        anl,
        cats,
        prods,
        ords,
        scheds,
        staff,
        custs,
        pays,
        coups,
        revs,
        sup,
        sets,
        qrs,
        bans,
        nLogs,
        rests,
        refAnl,
      ] = await Promise.all([
        apiRequest('/api/admin/dashboard/'),
        apiRequest('/api/admin/analytics/'),
        apiRequest('/api/categories/'),
        apiRequest(
          `/api/products/?include_unavailable=true&page_size=100&search=${encodeURIComponent(prodSearch)}`,
        ),
        apiRequest('/api/admin/orders/'),
        apiRequest('/api/admin/scheduled-orders/'),
        apiRequest('/api/admin/delivery-staff/'),
        apiRequest('/api/admin/customers/'),
        apiRequest('/api/admin/payments/'),
        apiRequest('/api/admin/coupons/'),
        apiRequest('/api/admin/reviews/'),
        apiRequest('/api/support/conversations/'),
        apiRequest('/api/settings/'),
        apiRequest('/api/admin/qr/logs/'),
        apiRequest('/api/admin/banners/'),
        apiRequest('/api/notifications/logs/'),
        apiRequest('/api/admin/restaurants/'),
        apiRequest('/api/admin/referrals/'),
      ]);
      setDashboard(dash);
      setAnalytics(anl);
      setCategories(cats);
      setProducts(prods.items);
      setOrders(ords);
      setScheduledOrders(scheds);
      setRiders(staff);
      setCustomers(custs);
      setPayments(pays);
      setCoupons(coups);
      setReviews(revs);
      setSupportConvs(sup);
      if (sup.length > 0 && !activeConvId) setActiveConvId(sup[0].id);
      setSettingsForm(sets);
      setRotationInterval(sets.rotation_interval_sec || 8);
      setDailySpecialIdsInput((sets.daily_special_ids_json || '').replace(/[\[\]\s]/g, ''));
      setQrLogs(qrs);
      setBanners(bans);
      setNotifLogs(nLogs);
      setRestaurants(rests);
      setReferralAnalytics(refAnl);
    } catch (err) {
      console.error(err);
    }
  }, [user, prodSearch, activeConvId]);

  useEffect(() => {
    loadAll();
  }, [loadAll, lastOrderUpdateTick]);

  useEffect(() => {
    if (!activeConvId || user?.role !== 'admin') return;
    apiRequest(`/api/support/messages/${activeConvId}/`)
      .then((msgs) => {
        setSupportMsgs(msgs);
        apiRequest(`/api/support/conversations/${activeConvId}/read/`, { method: 'POST' }).catch(() => {});
      })
      .catch(() => {});
  }, [activeConvId, user, lastOrderUpdateTick]);

  if (!user || user.role !== 'admin') {
    return (
      <div className="mx-auto max-w-xl px-4 py-20 text-center">
        <h2 className="font-display text-2xl font-bold text-[#263238]">Administrator Access Required</h2>
        <p className="mt-2 text-xs text-[#263238]/70">Sign in with an administrator account to manage the food shop.</p>
      </div>
    );
  }

  const handleImageUpload = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const res = await apiRequest('/api/admin/products/upload-image/', {
          method: 'POST',
          body: JSON.stringify({ data_url: reader.result, filename: file.name }),
        });
        setProdForm((prev) => ({ ...prev, image_url: res.image_url }));
        notifyToast('Food image uploaded to media storage', 'success');
      } catch (err) {
        notifyToast(err instanceof Error ? err.message : 'Upload failed', 'error');
      }
    };
    reader.readAsDataURL(file);
  };

  const handleAdminAttachment = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const res = await apiRequest('/api/support/upload-attachment/', {
          method: 'POST',
          body: JSON.stringify({ data_url: reader.result, filename: file.name }),
        });
        setAdminAttachment(res);
        notifyToast(`Attached ${file.name}`, 'success');
      } catch (err) {
        notifyToast(err instanceof Error ? err.message : 'Upload failed', 'error');
      }
    };
    reader.readAsDataURL(file);
  };

  return (
    <div className="mx-auto max-w-[1440px] px-4 py-8 sm:px-8">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#263238]/10 pb-5">
        <div>
          <h1 className="font-display text-3xl font-bold text-[#263238]">Admin Management Console</h1>
          <p className="mt-1 text-xs text-[#263238]/70">
            SQLite Operations · QR, Rotation, Scheduling, Multi-Channel Alerts, Razorpay &amp; Support
          </p>
        </div>

        <div className="flex flex-wrap gap-1.5 rounded-xl border border-[#263238]/10 bg-white p-1">
          {[
            { id: 'overview', label: 'Overview', icon: BarChart3 },
            { id: 'analytics', label: 'Reports', icon: BarChart3 },
            { id: 'products', label: 'Products', icon: Package },
            { id: 'categories', label: 'Categories', icon: FolderTree },
            { id: 'orders', label: 'Orders', icon: ShoppingCart },
            { id: 'scheduled', label: 'Scheduled', icon: CalendarClock },
            { id: 'qr', label: 'QR Manager', icon: QrCode },
            { id: 'rotation', label: 'Rotation & Ads', icon: RefreshCw },
            { id: 'notifications', label: 'Alerts', icon: Bell },
            { id: 'restaurants', label: 'Tables & Backup', icon: Store },
            { id: 'referrals', label: 'Referrals', icon: Gift },
            { id: 'customers', label: 'Customers', icon: Users },
            { id: 'payments', label: 'Payments', icon: CreditCard },
            { id: 'coupons', label: 'Coupons', icon: Tag },
            { id: 'reviews', label: 'Reviews', icon: Star },
            { id: 'support', label: 'Support', icon: HelpCircle },
            { id: 'settings', label: 'Settings', icon: SettingsIcon },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[11px] font-semibold whitespace-nowrap shrink-0 transition-colors ${
                tab === t.id ? 'bg-[#263238] text-white' : 'text-[#263238]/70 hover:text-[#263238]'
              }`}
            >
              <t.icon className="h-3.5 w-3.5" />
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* OVERVIEW */}
      {tab === 'overview' && dashboard && (
        <div className="mt-6 space-y-6">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
            {[
              { label: 'Total Revenue', val: `₹${dashboard.stats.totalRevenue.toFixed(2)}` },
              { label: 'Total Orders', val: dashboard.stats.totalOrders },
              { label: 'Pending Orders', val: dashboard.stats.pendingOrders },
              { label: 'Food Products', val: dashboard.stats.totalProducts },
              { label: 'Customers', val: dashboard.stats.totalCustomers },
            ].map((kpi) => (
              <div key={kpi.label} className="rounded-2xl border border-[#263238]/10 bg-white p-4">
                <p className="text-xs text-[#263238]/65">{kpi.label}</p>
                <p className="mt-1 font-mono text-2xl font-bold text-[#263238] tabular-nums">{kpi.val}</p>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <div className="lg:col-span-5 rounded-2xl border border-[#263238]/10 bg-white p-5">
              <h2 className="flex items-center gap-2 font-display text-lg font-bold text-[#263238]">
                <AlertTriangle className="h-4 w-4 text-[#FF8C42]" /> Low-Stock Alerts (≤{' '}
                {settingsForm?.low_stock_threshold ?? 8})
              </h2>
              <div className="mt-3 space-y-2.5">
                {dashboard.lowStockProducts.length === 0 ? (
                  <p className="text-xs text-[#263238]/65">All 160 dishes are well stocked.</p>
                ) : (
                  dashboard.lowStockProducts.map((p) => (
                    <div key={p.id} className="flex items-center justify-between rounded-xl bg-[#FFF8ED] p-3 text-xs">
                      <div>
                        <p className="font-semibold text-[#263238]">{p.name}</p>
                        <p className="text-[11px] text-[#263238]/60">{p.category_name}</p>
                      </div>
                      <span className="font-mono font-bold text-[#FF8C42]">{p.stock} left</span>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="lg:col-span-7 rounded-2xl border border-[#263238]/10 bg-white p-5">
              <h2 className="font-display text-lg font-bold text-[#263238]">Recent Orders</h2>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[#263238]/10 text-[#263238]/60">
                      <th className="py-2">Order #</th>
                      <th className="py-2">Customer</th>
                      <th className="py-2">Amount</th>
                      <th className="py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {dashboard.recentOrders.slice(0, 8).map((o) => (
                      <tr key={o.id} className="border-b border-[#263238]/6">
                        <td className="py-2.5 font-mono font-semibold">{o.order_number}</td>
                        <td className="py-2.5">{o.customer_name}</td>
                        <td className="py-2.5 font-mono tabular-nums">₹{Number(o.total_amount).toFixed(2)}</td>
                        <td className="py-2.5 font-semibold text-[#2E8B57]">{o.order_status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ANALYTICS */}
      {tab === 'analytics' && analytics && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="rounded-2xl border border-[#263238]/10 bg-white p-5">
            <h3 className="font-display text-lg font-bold text-[#263238]">Daily Revenue Trend</h3>
            <div className="mt-4 space-y-2.5">
              {analytics.dailyRevenue.map((d) => {
                const maxRev = Math.max(...analytics.dailyRevenue.map((r) => r.revenue), 1);
                const pct = Math.max(8, Math.round((d.revenue / maxRev) * 100));
                return (
                  <div key={d.date} className="text-xs">
                    <div className="flex justify-between">
                      <span className="font-mono text-[#263238]/75">
                        {d.date} ({d.orders_count} orders)
                      </span>
                      <span className="font-mono font-semibold tabular-nums">₹{Number(d.revenue).toFixed(0)}</span>
                    </div>
                    <div className="mt-1 h-2.5 w-full overflow-hidden rounded-full bg-[#FFF8ED]">
                      <div className="h-full rounded-full bg-[#2E8B57]" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="rounded-2xl border border-[#263238]/10 bg-white p-5">
            <h3 className="font-display text-lg font-bold text-[#263238]">Revenue by Category &amp; Payment</h3>
            <div className="mt-4 space-y-2.5">
              {analytics.byCategory.map((c) => (
                <div key={c.category} className="flex items-center justify-between rounded-xl bg-[#FFF8ED] px-3 py-2 text-xs">
                  <span className="font-semibold text-[#263238]">{c.category}</span>
                  <span className="font-mono tabular-nums">
                    {c.units_sold} units · ₹{Number(c.revenue).toFixed(0)}
                  </span>
                </div>
              ))}
            </div>
            <h4 className="mt-5 text-xs font-bold text-[#263238]">By Payment Method</h4>
            <div className="mt-2 grid grid-cols-2 gap-2 text-xs">
              {analytics.byPaymentMethod.map((pm) => (
                <div key={pm.method} className="rounded-xl border border-[#263238]/10 p-2.5">
                  <p className="font-semibold">{pm.method}</p>
                  <p className="font-mono text-[#2E8B57]">
                    {pm.count} orders · ₹{Number(pm.revenue).toFixed(0)}
                  </p>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-[#263238]/10 bg-white p-5 lg:col-span-2">
            <h3 className="font-display text-lg font-bold text-[#263238]">Best-Selling Food Products</h3>
            <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-5 text-xs">
              {analytics.bestSelling.map((b) => (
                <div key={b.id} className="rounded-xl bg-[#FFF8ED] p-3">
                  <p className="font-semibold text-[#263238] truncate">{b.name}</p>
                  <p className="text-[11px] text-[#263238]/65">{b.category_name}</p>
                  <p className="mt-1.5 font-mono font-bold text-[#2E8B57]">
                    {b.sales_count} sold · ₹{b.price}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* PRODUCTS & STOCK */}
      {tab === 'products' && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (prodForm.id) {
                await apiRequest(`/api/admin/products/${prodForm.id}/`, {
                  method: 'PUT',
                  body: JSON.stringify({ ...prodForm, is_available: prodForm.stock > 0 }),
                });
                notifyToast('Product updated', 'success');
              } else {
                await apiRequest('/api/admin/products/', {
                  method: 'POST',
                  body: JSON.stringify(prodForm),
                });
                notifyToast('New dish added to SQLite', 'success');
              }
              setProdForm({
                id: 0,
                name: '',
                category_id: categories[0]?.id || 1,
                description: '',
                ingredients: '',
                price: 199,
                is_veg: true,
                stock: 25,
                prep_time_mins: 20,
                image_url: '',
              });
              loadAll();
            }}
            className="lg:col-span-4 rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3 text-xs h-fit"
          >
            <h3 className="font-display text-base font-bold text-[#263238]">
              {prodForm.id ? 'Edit Food Product' : 'Add New Food Product'}
            </h3>
            <input
              required
              placeholder="Dish Name"
              value={prodForm.name}
              onChange={(e) => setProdForm({ ...prodForm, name: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <select
              value={prodForm.category_id}
              onChange={(e) => setProdForm({ ...prodForm, category_id: Number(e.target.value) })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            >
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <textarea
              required
              rows={2}
              placeholder="Description"
              value={prodForm.description}
              onChange={(e) => setProdForm({ ...prodForm, description: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <input
              required
              placeholder="Ingredients (comma-separated)"
              value={prodForm.ingredients}
              onChange={(e) => setProdForm({ ...prodForm, ingredients: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <div className="grid grid-cols-3 gap-2">
              <input
                type="number"
                required
                placeholder="Price ₹"
                value={prodForm.price}
                onChange={(e) => setProdForm({ ...prodForm, price: Number(e.target.value) })}
                className="rounded-xl border border-[#263238]/15 p-2.5"
              />
              <input
                type="number"
                required
                placeholder="Stock"
                value={prodForm.stock}
                onChange={(e) => setProdForm({ ...prodForm, stock: Number(e.target.value) })}
                className="rounded-xl border border-[#263238]/15 p-2.5"
              />
              <input
                type="number"
                required
                placeholder="Prep min"
                value={prodForm.prep_time_mins}
                onChange={(e) => setProdForm({ ...prodForm, prep_time_mins: Number(e.target.value) })}
                className="rounded-xl border border-[#263238]/15 p-2.5"
              />
            </div>

            <label className="flex items-center gap-2 font-semibold">
              <input
                type="checkbox"
                checked={prodForm.is_veg}
                onChange={(e) => setProdForm({ ...prodForm, is_veg: e.target.checked })}
                className="accent-[#2E8B57]"
              />
              Vegetarian Dish
            </label>

            <div className="rounded-xl border border-dashed border-[#263238]/20 p-3">
              <label className="flex cursor-pointer items-center gap-2 font-semibold text-[#2E8B57]">
                <ImagePlus className="h-4 w-4" />
                <span>Upload Food Photo (PNG/JPG/WEBP)</span>
                <input type="file" accept="image/*" onChange={handleImageUpload} className="hidden" />
              </label>
              {prodForm.image_url && (
                <img src={prodForm.image_url} alt="Preview" className="mt-2 h-24 w-32 rounded-lg object-cover" />
              )}
            </div>

            <button type="submit" className="w-full rounded-xl bg-[#2E8B57] py-2.5 font-semibold text-white">
              {prodForm.id ? 'Save Changes' : 'Create Product'}
            </button>
          </form>

          <div className="lg:col-span-8 rounded-2xl border border-[#263238]/10 bg-white p-5">
            <div className="flex items-center justify-between gap-3 mb-4">
              <h3 className="font-display text-lg font-bold text-[#263238]">
                Catalog &amp; Stock ({products.length} loaded · includes hidden out-of-stock)
              </h3>
              <input
                placeholder="Search products..."
                value={prodSearch}
                onChange={(e) => setProdSearch(e.target.value)}
                className="rounded-xl border border-[#263238]/15 px-3 py-2 text-xs w-60"
              />
            </div>
            <div className="max-h-[580px] overflow-y-auto space-y-2">
              {products.map((p) => (
                <div key={p.id} className="flex items-center justify-between gap-3 rounded-xl bg-[#FFF8ED] p-2.5 text-xs">
                  <div className="flex items-center gap-3 min-w-0">
                    <img
                      src={p.image_url}
                      alt={p.name}
                      referrerPolicy="no-referrer"
                      className="h-11 w-14 shrink-0 rounded-lg object-cover bg-white"
                    />
                    <div className="min-w-0">
                      <p className="truncate font-semibold text-[#263238]">
                        {p.name} {!p.is_available || p.stock <= 0 ? <span className="text-red-600">(Hidden/Out of Stock)</span> : null}
                      </p>
                      <p className="text-[11px] text-[#263238]/65">
                        ID #{p.id} · {p.category_name} · ₹{p.price} · Stock: <strong className="font-mono">{p.stock}</strong>
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      type="button"
                      onClick={() =>
                        setProdForm({
                          id: p.id,
                          name: p.name,
                          category_id: p.category_id,
                          description: p.description,
                          ingredients: p.ingredients,
                          price: p.price,
                          is_veg: p.is_veg,
                          stock: p.stock,
                          prep_time_mins: p.prep_time_mins,
                          image_url: p.image_url,
                        })
                      }
                      className="rounded-lg border border-[#263238]/15 bg-white px-2.5 py-1.5 font-semibold"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        await apiRequest(`/api/admin/products/${p.id}/`, { method: 'DELETE' });
                        notifyToast('Product deleted/archived', 'info');
                        loadAll();
                      }}
                      className="p-1.5 text-red-500 hover:bg-red-50 rounded-lg"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* CATEGORIES */}
      {tab === 'categories' && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              await apiRequest('/api/admin/categories/', { method: 'POST', body: JSON.stringify(catForm) });
              setCatForm({ name: '', description: '' });
              notifyToast('Category added', 'success');
              loadAll();
              refreshSettingsAndCategories();
            }}
            className="lg:col-span-4 rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3 text-xs h-fit"
          >
            <h3 className="font-display text-base font-bold text-[#263238]">Add Category</h3>
            <input
              required
              placeholder="Category Name"
              value={catForm.name}
              onChange={(e) => setCatForm({ ...catForm, name: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <textarea
              rows={2}
              placeholder="Description"
              value={catForm.description}
              onChange={(e) => setCatForm({ ...catForm, description: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <button type="submit" className="w-full rounded-xl bg-[#2E8B57] py-2.5 font-semibold text-white">
              Create Category
            </button>
          </form>

          <div className="lg:col-span-8 grid grid-cols-1 gap-3 sm:grid-cols-2">
            {categories.map((c) => (
              <div key={c.id} className="flex items-center justify-between rounded-2xl border border-[#263238]/10 bg-white p-4 text-xs">
                <div>
                  <p className="font-bold text-[#263238]">{c.name}</p>
                  <p className="text-[#263238]/65">{c.product_count} products</p>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      await apiRequest(`/api/admin/categories/${c.id}/`, { method: 'DELETE' });
                      loadAll();
                      refreshSettingsAndCategories();
                    } catch (err) {
                      notifyToast(err instanceof Error ? err.message : 'Cannot delete', 'error');
                    }
                  }}
                  className="text-red-500 p-1.5"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ORDERS & DELIVERY ASSIGNMENT */}
      {tab === 'orders' && (
        <div className="mt-6 space-y-3">
          {orders.map((o) => (
            <div key={o.id} className="rounded-2xl border border-[#263238]/10 bg-white p-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <span className="font-mono font-bold text-[#263238]">{o.order_number}</span> (ID #{o.id}) · {o.customer_name} ·{' '}
                  <span className="font-mono font-semibold">₹{Number(o.total_amount).toFixed(2)}</span> ({o.payment_method}:{' '}
                  {o.payment_status})
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <select
                    value={o.order_status}
                    onChange={async (e) => {
                      await apiRequest(`/api/admin/orders/${o.id}/status/`, {
                        method: 'POST',
                        body: JSON.stringify({ order_status: e.target.value }),
                      });
                      notifyToast(`Order ${o.order_number} updated`, 'success');
                      loadAll();
                    }}
                    className="rounded-lg border border-[#263238]/15 bg-[#FFF8ED] px-2.5 py-1.5 font-semibold"
                  >
                    {['PLACED', 'CONFIRMED', 'PREPARING', 'READY_FOR_PICKUP', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED'].map(
                      (st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ),
                    )}
                  </select>

                  <select
                    value={o.delivery_staff_id || ''}
                    onChange={async (e) => {
                      await apiRequest(`/api/admin/orders/${o.id}/status/`, {
                        method: 'POST',
                        body: JSON.stringify({ delivery_staff_id: e.target.value ? Number(e.target.value) : null }),
                      });
                      notifyToast('Delivery rider assigned', 'success');
                      loadAll();
                    }}
                    className="rounded-lg border border-[#263238]/15 bg-[#FFF8ED] px-2.5 py-1.5"
                  >
                    <option value="">Assign Delivery Rider...</option>
                    {riders.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.full_name} ({r.zone})
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* SCHEDULED & RECURRING ORDERS MANAGEMENT */}
      {tab === 'scheduled' && (
        <div className="mt-6 space-y-3">
          {scheduledOrders.map((s) => (
            <div key={s.id} className="rounded-2xl border border-[#263238]/10 bg-white p-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="font-bold text-[#263238]">
                    #{s.id} · {s.customer_name} · {s.meal_slot} ({s.scheduled_date} · {s.time_window})
                  </p>
                  <p className="text-[#263238]/70">
                    Recurrence: <strong className="uppercase">{s.recurrence}</strong> · Status:{' '}
                    <strong className="text-[#2E8B57]">{s.status}</strong> · ₹{Number(s.total_amount).toFixed(2)}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={async () => {
                      await apiRequest(`/api/admin/scheduled-orders/${s.id}/action/`, {
                        method: 'POST',
                        body: JSON.stringify({ action: 'remind' }),
                      });
                      notifyToast('Multi-channel reminder sent!', 'success');
                      loadAll();
                    }}
                    className="rounded-lg border border-[#263238]/15 px-3 py-1.5 font-semibold hover:bg-[#FFF8ED]"
                  >
                    Send Reminder
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      await apiRequest(`/api/admin/scheduled-orders/${s.id}/action/`, {
                        method: 'POST',
                        body: JSON.stringify({ action: 'dispatch' }),
                      });
                      notifyToast('Dispatched to kitchen!', 'success');
                      loadAll();
                    }}
                    className="rounded-lg bg-[#2E8B57] px-3 py-1.5 font-semibold text-white"
                  >
                    Dispatch to Kitchen
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      await apiRequest(`/api/admin/scheduled-orders/${s.id}/action/`, {
                        method: 'POST',
                        body: JSON.stringify({ action: 'cancel' }),
                      });
                      notifyToast('Scheduled order cancelled', 'info');
                      loadAll();
                    }}
                    className="rounded-lg border border-red-200 px-3 py-1.5 font-semibold text-red-600"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* QR CODE GENERATOR & VERIFICATION LOGS */}
      {tab === 'qr' && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-4 rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3 text-xs h-fit">
            <h3 className="font-display text-base font-bold text-[#263238]">Generate Signed QR Code</h3>
            <select
              value={qrGenForm.code_type}
              onChange={(e) => setQrGenForm({ ...qrGenForm, code_type: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            >
              <option value="table">Table Ordering QR</option>
              <option value="menu">Restaurant Menu QR</option>
              <option value="order">Order Verification QR (by Order ID)</option>
            </select>
            <input
              required
              placeholder="Reference ID (e.g. table_5, main, or order ID 1)"
              value={qrGenForm.reference_id}
              onChange={(e) => setQrGenForm({ ...qrGenForm, reference_id: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <button
              type="button"
              onClick={async () => {
                const res = await apiRequest('/api/admin/qr/generate/', {
                  method: 'POST',
                  body: JSON.stringify(qrGenForm),
                });
                setGeneratedQr(res);
                notifyToast('Signed QR generated!', 'success');
                loadAll();
              }}
              className="w-full rounded-xl bg-[#2E8B57] py-2.5 font-semibold text-white"
            >
              Generate &amp; Sign QR
            </button>
            {generatedQr && (
              <div className="rounded-xl bg-[#FFF8ED] p-3 text-center space-y-2">
                <img src={svgToDataUrl(generatedQr.qr_svg)} alt="Generated QR" className="mx-auto h-36 w-36 bg-white p-1 rounded-lg" />
                <p className="break-all font-mono text-[10px]">{generatedQr.qr_token}</p>
                <button
                  type="button"
                  onClick={() => downloadSvgAsFile(generatedQr.qr_svg, `${qrGenForm.code_type}-${qrGenForm.reference_id}.svg`)}
                  className="inline-flex items-center gap-1 rounded-lg bg-[#263238] px-3 py-1.5 text-white font-semibold"
                >
                  <Download className="h-3.5 w-3.5" /> Download SVG
                </button>
              </div>
            )}
          </div>

          <div className="lg:col-span-8 rounded-2xl border border-[#263238]/10 bg-white p-5 overflow-x-auto text-xs">
            <h3 className="mb-3 font-display text-lg font-bold text-[#263238]">QR Verification &amp; Scan Logs</h3>
            <table className="w-full text-left">
              <thead>
                <tr className="border-b border-[#263238]/10 text-[#263238]/60">
                  <th className="py-2">Type</th>
                  <th className="py-2">Ref</th>
                  <th className="py-2">Token</th>
                  <th className="py-2">Scans</th>
                </tr>
              </thead>
              <tbody>
                {qrLogs.map((q) => (
                  <tr key={q.id} className="border-b border-[#263238]/6">
                    <td className="py-2 uppercase font-bold text-[#2E8B57]">{q.code_type}</td>
                    <td className="py-2 font-mono">{q.reference_id}</td>
                    <td className="py-2 font-mono text-[10px] max-w-xs truncate">{q.token_hash}</td>
                    <td className="py-2 font-mono font-bold">{q.scan_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* DYNAMIC FOOD ROTATION & PROMOTIONAL BANNERS */}
      {tab === 'rotation' && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-5 space-y-5 text-xs">
            <div className="rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3">
              <h3 className="font-display text-base font-bold text-[#263238]">Rotation Interval &amp; Daily Specials</h3>
              <label className="block font-semibold">
                Homepage Rotation Interval (seconds)
                <input
                  type="number"
                  min={3}
                  max={60}
                  value={rotationInterval}
                  onChange={(e) => setRotationInterval(Number(e.target.value))}
                  className="mt-1 w-full rounded-xl border border-[#263238]/15 p-2.5"
                />
              </label>
              <label className="block font-semibold">
                Daily Specials Product IDs (comma-separated)
                <input
                  value={dailySpecialIdsInput}
                  onChange={(e) => setDailySpecialIdsInput(e.target.value)}
                  placeholder="e.g. 1,5,12,24"
                  className="mt-1 w-full rounded-xl border border-[#263238]/15 p-2.5 font-mono"
                />
              </label>
              <button
                type="button"
                onClick={async () => {
                  const ids = dailySpecialIdsInput
                    .split(',')
                    .map((s) => Number(s.trim()))
                    .filter((n) => !Number.isNaN(n) && n > 0);
                  await apiRequest('/api/admin/rotation/', {
                    method: 'PUT',
                    body: JSON.stringify({ rotation_interval_sec: rotationInterval, daily_special_ids: ids }),
                  });
                  notifyToast('Dynamic rotation settings updated!', 'success');
                  loadAll();
                }}
                className="w-full rounded-xl bg-[#2E8B57] py-2.5 font-semibold text-white"
              >
                Save Rotation Config
              </button>
            </div>

            <form
              onSubmit={async (e) => {
                e.preventDefault();
                await apiRequest('/api/admin/banners/', { method: 'POST', body: JSON.stringify(bannerForm) });
                setBannerForm({
                  title: '',
                  subtitle: '',
                  badge_text: 'Limited Offer',
                  cta_label: 'Explore Now',
                  target_category_slug: 'all',
                  start_date: '2025-01-01',
                  end_date: '2028-12-31',
                });
                notifyToast('Scheduled promotional banner created', 'success');
                loadAll();
              }}
              className="rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-2.5"
            >
              <h3 className="font-display text-base font-bold text-[#263238]">Create Scheduled Promo Banner</h3>
              <input
                required
                placeholder="Banner Headline"
                value={bannerForm.title}
                onChange={(e) => setBannerForm({ ...bannerForm, title: e.target.value })}
                className="w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
              <input
                required
                placeholder="Subtitle"
                value={bannerForm.subtitle}
                onChange={(e) => setBannerForm({ ...bannerForm, subtitle: e.target.value })}
                className="w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="date"
                  value={bannerForm.start_date}
                  onChange={(e) => setBannerForm({ ...bannerForm, start_date: e.target.value })}
                  className="rounded-xl border border-[#263238]/15 p-2"
                />
                <input
                  type="date"
                  value={bannerForm.end_date}
                  onChange={(e) => setBannerForm({ ...bannerForm, end_date: e.target.value })}
                  className="rounded-xl border border-[#263238]/15 p-2"
                />
              </div>
              <button type="submit" className="w-full rounded-xl bg-[#263238] py-2.5 font-semibold text-white">
                Add Promo Banner
              </button>
            </form>
          </div>

          <div className="lg:col-span-7 space-y-3 text-xs">
            {banners.map((b) => (
              <div key={b.id} className="flex items-center justify-between gap-3 rounded-2xl border border-[#263238]/10 bg-white p-4">
                <div>
                  <p className="font-bold text-[#263238]">{b.title}</p>
                  <p className="text-[#263238]/70">{b.subtitle}</p>
                  <p className="mt-1 font-mono text-[10px] text-[#2E8B57]">
                    Active Window: {b.start_date} → {b.end_date}
                  </p>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={async () => {
                      await apiRequest(`/api/admin/banners/${b.id}/`, {
                        method: 'PUT',
                        body: JSON.stringify({ is_active: !b.is_active }),
                      });
                      loadAll();
                    }}
                    className="rounded-lg border border-[#263238]/15 px-2.5 py-1 font-semibold"
                  >
                    {b.is_active ? 'Active' : 'Paused'}
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      await apiRequest(`/api/admin/banners/${b.id}/`, { method: 'DELETE' });
                      loadAll();
                    }}
                    className="p-1 text-red-500"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* MULTI-CHANNEL NOTIFICATIONS BROADCAST & LOGS */}
      {tab === 'notifications' && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12 text-xs">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const res = await apiRequest('/api/admin/notifications/broadcast/', {
                method: 'POST',
                body: JSON.stringify(broadcastForm),
              });
              setBroadcastForm({ title: '', message: '', category: 'promo' });
              notifyToast(
                `Dispatched to ${res.sent_users} consented user(s), skipped ${res.skipped_no_consent} opted-out.`,
                'success',
              );
              loadAll();
            }}
            className="lg:col-span-4 rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3 h-fit"
          >
            <h3 className="font-display text-base font-bold text-[#263238]">Broadcast Notification</h3>
            <p className="text-[#263238]/65">
              Promotional alerts respect customer marketing consent and channel preferences automatically.
            </p>
            <select
              value={broadcastForm.category}
              onChange={(e) => setBroadcastForm({ ...broadcastForm, category: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            >
              <option value="promo">Promotional Offer (Consent Checked)</option>
              <option value="account">Service / Kitchen Announcement</option>
            </select>
            <input
              required
              placeholder="Alert Title"
              value={broadcastForm.title}
              onChange={(e) => setBroadcastForm({ ...broadcastForm, title: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <textarea
              required
              rows={3}
              placeholder="Message content..."
              value={broadcastForm.message}
              onChange={(e) => setBroadcastForm({ ...broadcastForm, message: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <button type="submit" className="w-full rounded-xl bg-[#2E8B57] py-2.5 font-semibold text-white">
              Dispatch Multi-Channel Alert
            </button>
          </form>

          <div className="lg:col-span-8 rounded-2xl border border-[#263238]/10 bg-white p-5 max-h-[540px] overflow-y-auto">
            <h3 className="mb-3 font-display text-lg font-bold text-[#263238]">Email, SMS, WhatsApp &amp; Push Logs</h3>
            <div className="space-y-2">
              {notifLogs.map((l) => (
                <div key={l.id} className="flex items-center justify-between rounded-xl bg-[#FFF8ED] p-3">
                  <div>
                    <p className="font-bold text-[#263238]">
                      [{l.channel.toUpperCase()}] {l.title}
                    </p>
                    <p className="text-[11px] text-[#263238]/65">
                      Recipient: {l.user_name || 'Customer'} · Category: {l.category}
                    </p>
                  </div>
                  <span className="font-mono font-semibold text-[#2E8B57]">{l.status}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* RESTAURANTS, TABLES & DATABASE BACKUP */}
      {tab === 'restaurants' && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12 text-xs">
          <div className="lg:col-span-5 space-y-5">
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                await apiRequest('/api/admin/restaurants/', { method: 'POST', body: JSON.stringify(restForm) });
                setRestForm({ name: '', cuisine: '', address: '', phone: '', tables_count: 6 });
                notifyToast('Restaurant & table QR codes created!', 'success');
                loadAll();
              }}
              className="rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3"
            >
              <h3 className="font-display text-base font-bold text-[#263238]">Add Restaurant Branch</h3>
              <input
                required
                placeholder="Branch Name"
                value={restForm.name}
                onChange={(e) => setRestForm({ ...restForm, name: e.target.value })}
                className="w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
              <input
                placeholder="Cuisine Focus"
                value={restForm.cuisine}
                onChange={(e) => setRestForm({ ...restForm, cuisine: e.target.value })}
                className="w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
              <input
                required
                placeholder="Address"
                value={restForm.address}
                onChange={(e) => setRestForm({ ...restForm, address: e.target.value })}
                className="w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
              <div className="grid grid-cols-2 gap-2">
                <input
                  required
                  placeholder="Phone"
                  value={restForm.phone}
                  onChange={(e) => setRestForm({ ...restForm, phone: e.target.value })}
                  className="rounded-xl border border-[#263238]/15 p-2.5"
                />
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={restForm.tables_count}
                  onChange={(e) => setRestForm({ ...restForm, tables_count: Number(e.target.value) })}
                  className="rounded-xl border border-[#263238]/15 p-2.5"
                />
              </div>
              <button type="submit" className="w-full rounded-xl bg-[#2E8B57] py-2.5 font-semibold text-white">
                Create Branch &amp; Table QRs
              </button>
            </form>

            <div className="rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3">
              <h3 className="font-display text-base font-bold text-[#263238] flex items-center gap-1.5">
                <Database className="h-4 w-4 text-[#FF8C42]" /> SQLite Database Backup
              </h3>
              <button
                type="button"
                onClick={async () => {
                  const res = await apiRequest('/api/admin/backup/', {
                    method: 'POST',
                  });
                  setBackupResult(res);
                  notifyToast(`Snapshot ${res.filename} saved!`, 'success');
                }}
                className="w-full rounded-xl bg-[#263238] py-2.5 font-semibold text-white"
              >
                Create Instant SQLite Backup
              </button>
              {backupResult && (
                <div className="rounded-xl bg-[#FFF8ED] p-3">
                  <p className="font-semibold text-[#2E8B57]">
                    Saved {backupResult.filename} ({Math.round(backupResult.size_bytes / 1024)} KB)
                  </p>
                </div>
              )}
            </div>
          </div>

          <div className="lg:col-span-7 space-y-3">
            {restaurants.map((r) => (
              <div key={r.id} className="rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-2">
                <div className="flex items-center justify-between">
                  <p className="font-display text-base font-bold text-[#263238]">{r.name}</p>
                  <span className="font-mono text-[#2E8B57]">★ {r.rating}</span>
                </div>
                <p className="text-[#263238]/70">
                  {r.cuisine} · {r.address} · {r.phone}
                </p>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {r.tables?.map((t) => (
                    <span key={t.id} className="rounded-lg bg-[#FFF8ED] px-2.5 py-1 font-mono text-[11px]">
                      Table #{t.table_number}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* REFERRALS & SOCIAL SHARE ANALYTICS */}
      {tab === 'referrals' && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12 text-xs">
          <div className="lg:col-span-5 rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3">
            <h3 className="font-display text-base font-bold text-[#263238]">Social Share Channels</h3>
            {referralAnalytics.shareStats.length === 0 ? (
              <p className="text-[#263238]/65">No social shares recorded yet.</p>
            ) : (
              referralAnalytics.shareStats.map((s, idx) => (
                <div key={idx} className="flex justify-between rounded-xl bg-[#FFF8ED] p-3">
                  <span className="font-semibold uppercase">
                    {s.platform} ({s.target_type})
                  </span>
                  <span className="font-mono font-bold text-[#2E8B57]">{s.shares_count} shares</span>
                </div>
              ))
            )}
          </div>
          <div className="lg:col-span-7 rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3">
            <h3 className="font-display text-base font-bold text-[#263238]">Referral Conversions</h3>
            {referralAnalytics.referrals.map((r) => (
              <div key={r.id} className="flex justify-between rounded-xl bg-[#FFF8ED] p-3">
                <div>
                  <p className="font-semibold">
                    {r.referrer_name} ({r.referral_code}) → {r.referred_name || 'Pending Signup'}
                  </p>
                  <p className="text-[11px] text-[#263238]/65">{r.status}</p>
                </div>
                <span className="font-mono font-bold text-[#FF8C42]">+{r.reward_amount} pts</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* CUSTOMERS */}
      {tab === 'customers' && (
        <div className="mt-6 rounded-2xl border border-[#263238]/10 bg-white p-5 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#263238]/10 text-[#263238]/60">
                <th className="py-2">Name</th>
                <th className="py-2">Email</th>
                <th className="py-2">Orders</th>
                <th className="py-2">Total Spent</th>
                <th className="py-2">Action</th>
              </tr>
            </thead>
            <tbody>
              {customers.map((c) => (
                <tr key={c.id} className="border-b border-[#263238]/6">
                  <td className="py-2.5 font-semibold">{c.full_name}</td>
                  <td className="py-2.5">{c.email}</td>
                  <td className="py-2.5 font-mono">{c.order_count}</td>
                  <td className="py-2.5 font-mono">₹{Number(c.total_spent).toFixed(2)}</td>
                  <td className="py-2.5">
                    <button
                      type="button"
                      onClick={async () => {
                        await apiRequest(`/api/admin/customers/${c.id}/toggle/`, { method: 'POST' });
                        loadAll();
                      }}
                      className="rounded-lg border border-[#263238]/15 px-2.5 py-1 font-semibold"
                    >
                      {c.is_active ? 'Active (Suspend)' : 'Suspended (Activate)'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* PAYMENTS, RECEIPTS & REFUNDS */}
      {tab === 'payments' && (
        <div className="mt-6 rounded-2xl border border-[#263238]/10 bg-white p-5 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#263238]/10 text-[#263238]/60">
                <th className="py-2">Order #</th>
                <th className="py-2">Customer</th>
                <th className="py-2">Method</th>
                <th className="py-2">Reference</th>
                <th className="py-2">Amount</th>
                <th className="py-2">Status</th>
                <th className="py-2">Actions</th>
              </tr>
            </thead>
            <tbody>
              {payments.map((p) => (
                <tr key={p.id} className="border-b border-[#263238]/6">
                  <td className="py-2.5 font-mono font-semibold">{p.order_number}</td>
                  <td className="py-2.5">{p.customer_name}</td>
                  <td className="py-2.5">{p.method}</td>
                  <td className="py-2.5 font-mono text-[11px]">{p.transaction_ref}</td>
                  <td className="py-2.5 font-mono">₹{Number(p.amount).toFixed(2)}</td>
                  <td className="py-2.5 font-semibold">{p.status}</td>
                  <td className="py-2.5 flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        downloadAuthorizedFile(
                          `/api/payments/${p.id}/receipt/`,
                          `${p.receipt_number || `RCPT-${p.order_number}`}.pdf`,
                        )
                      }
                      className="inline-flex items-center gap-1 rounded-lg border border-[#263238]/15 px-2 py-1 font-semibold"
                    >
                      <FileDown className="h-3 w-3" /> Receipt
                    </button>
                    {p.status === 'PAID' && (
                      <button
                        type="button"
                        onClick={async () => {
                          await apiRequest(`/api/admin/payments/${p.id}/refund/`, { method: 'POST' });
                          notifyToast('Refund recorded & customer notified', 'info');
                          loadAll();
                        }}
                        className="rounded-lg border border-red-200 px-2.5 py-1 text-red-600 font-semibold"
                      >
                        Refund
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* COUPONS */}
      {tab === 'coupons' && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              await apiRequest('/api/admin/coupons/', { method: 'POST', body: JSON.stringify(couponForm) });
              setCouponForm({
                code: '',
                description: '',
                discount_type: 'percentage',
                discount_value: 15,
                min_order_amount: 299,
                max_discount: 150,
              });
              notifyToast('Coupon created', 'success');
              loadAll();
            }}
            className="lg:col-span-4 rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3 text-xs h-fit"
          >
            <h3 className="font-display text-base font-bold text-[#263238]">Create Coupon</h3>
            <input
              required
              placeholder="Code (e.g. WEEKEND25)"
              value={couponForm.code}
              onChange={(e) => setCouponForm({ ...couponForm, code: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5 uppercase"
            />
            <input
              required
              placeholder="Description"
              value={couponForm.description}
              onChange={(e) => setCouponForm({ ...couponForm, description: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <div className="grid grid-cols-2 gap-2">
              <select
                value={couponForm.discount_type}
                onChange={(e) => setCouponForm({ ...couponForm, discount_type: e.target.value })}
                className="rounded-xl border border-[#263238]/15 p-2.5"
              >
                <option value="percentage">Percentage (%)</option>
                <option value="fixed">Fixed (₹)</option>
              </select>
              <input
                type="number"
                required
                value={couponForm.discount_value}
                onChange={(e) => setCouponForm({ ...couponForm, discount_value: Number(e.target.value) })}
                className="rounded-xl border border-[#263238]/15 p-2.5"
              />
            </div>
            <button type="submit" className="w-full rounded-xl bg-[#2E8B57] py-2.5 font-semibold text-white">
              Create Coupon
            </button>
          </form>

          <div className="lg:col-span-8 space-y-2.5">
            {coupons.map((c) => (
              <div key={c.id} className="flex items-center justify-between rounded-2xl border border-[#263238]/10 bg-white p-4 text-xs">
                <div>
                  <p className="font-mono font-bold text-[#2E8B57]">
                    {c.code} · {c.discount_type === 'percentage' ? `${c.discount_value}%` : `₹${c.discount_value}`}
                  </p>
                  <p className="text-[#263238]/75">{c.description}</p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={async () => {
                      await apiRequest(`/api/admin/coupons/${c.id}/toggle/`, { method: 'POST' });
                      loadAll();
                    }}
                    className="rounded-lg border border-[#263238]/15 px-2.5 py-1 font-semibold"
                  >
                    {c.is_active ? 'Active' : 'Inactive'}
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      await apiRequest(`/api/admin/coupons/${c.id}/`, { method: 'DELETE' });
                      loadAll();
                    }}
                    className="text-red-500 p-1"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* REVIEWS MODERATION */}
      {tab === 'reviews' && (
        <div className="mt-6 space-y-3">
          {reviews.map((r) => (
            <div key={r.id} className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#263238]/10 bg-white p-4 text-xs">
              <div className="flex items-center gap-3">
                {r.photo_url && (
                  <img src={r.photo_url} alt="Review upload" className="h-14 w-16 rounded-lg object-cover" />
                )}
                <div>
                  <p className="font-bold text-[#263238]">
                    {r.product_name} · ★ {r.rating} by {r.reviewer_name}{' '}
                    <span className="ml-1 uppercase text-[10px] text-[#2E8B57]">
                      [{r.moderation_status || (r.is_approved ? 'approved' : 'hidden')}]
                    </span>
                    {r.reported_count ? (
                      <span className="ml-2 text-red-600">({r.reported_count} report(s))</span>
                    ) : null}
                  </p>
                  <p className="mt-1 text-[#263238]/75">{r.comment}</p>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {['approved', 'flagged', 'rejected'].map((status) => (
                  <button
                    key={status}
                    type="button"
                    onClick={async () => {
                      await apiRequest(`/api/admin/reviews/${r.id}/moderate/`, {
                        method: 'POST',
                        body: JSON.stringify({ status }),
                      });
                      notifyToast(`Review marked ${status}`, 'info');
                      loadAll();
                    }}
                    className={`rounded-lg border px-2.5 py-1.5 font-semibold capitalize ${
                      r.moderation_status === status ? 'border-[#2E8B57] bg-[#2E8B57]/10 text-[#2E8B57]' : 'border-[#263238]/15'
                    }`}
                  >
                    {status}
                  </button>
                ))}
                <button
                  type="button"
                  onClick={async () => {
                    await apiRequest(`/api/admin/reviews/${r.id}/`, { method: 'DELETE' });
                    loadAll();
                  }}
                  className="text-red-500 p-1.5"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* ADMIN SUPPORT INBOX */}
      {tab === 'support' && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-4 space-y-2">
            {supportConvs.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => setActiveConvId(c.id)}
                className={`w-full rounded-2xl border p-3.5 text-left text-xs ${
                  activeConvId === c.id ? 'border-[#2E8B57] bg-white' : 'border-[#263238]/10 bg-white/60'
                }`}
              >
                <p className="font-bold text-[#263238]">{c.customer_name}</p>
                <p className="text-[#263238]/75">{c.subject}</p>
              </button>
            ))}
          </div>
          <div className="lg:col-span-8 flex h-[440px] flex-col rounded-2xl border border-[#263238]/10 bg-white">
            <div className="flex-1 space-y-2.5 overflow-y-auto p-4 text-xs">
              {supportMsgs.map((m) => (
                <div key={m.id} className={`flex flex-col ${m.sender_role === 'admin' ? 'items-end' : 'items-start'}`}>
                  <span className="flex items-center gap-1 text-[10px] text-[#263238]/55">
                    <span>
                      {m.sender_name} · {new Date(m.created_at).toLocaleTimeString()}
                    </span>
                    {m.sender_role === 'admin' && (
                      <span className="inline-flex items-center gap-0.5 text-[#2E8B57]">
                        <CheckCheck className="h-3 w-3" /> {m.read_at ? 'Read' : m.delivery_status || 'Delivered'}
                      </span>
                    )}
                  </span>
                  <div
                    className={`max-w-[75%] whitespace-pre-line rounded-2xl px-3.5 py-2 ${
                      m.sender_role === 'admin' ? 'bg-[#263238] text-white' : 'bg-[#FFF8ED]'
                    }`}
                  >
                    {m.message}
                    {m.attachment_url && (
                      <div className="mt-1.5">
                        {m.attachment_url.match(/\.(png|jpg|jpeg|webp)$/i) ? (
                          <img src={m.attachment_url} alt={m.attachment_name || 'Attachment'} className="max-h-32 rounded-lg" />
                        ) : (
                          <a href={m.attachment_url} target="_blank" rel="noopener noreferrer" className="underline">
                            {m.attachment_name || 'Attachment'}
                          </a>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
            {activeConvId && (
              <div className="border-t border-[#263238]/10 p-3 space-y-2">
                {adminAttachment && (
                  <div className="flex items-center justify-between rounded-lg bg-[#FFF8ED] px-3 py-1 text-[11px]">
                    <span>Attached: {adminAttachment.attachment_name}</span>
                    <button type="button" onClick={() => setAdminAttachment(null)} className="text-red-600 font-semibold">
                      Remove
                    </button>
                  </div>
                )}
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    if (!supportReply.trim() && !adminAttachment) return;
                    await apiRequest('/api/support/messages/', {
                      method: 'POST',
                      body: JSON.stringify({
                        conversation_id: activeConvId,
                        message: supportReply,
                        ...(adminAttachment || {}),
                      }),
                    });
                    setSupportReply('');
                    setAdminAttachment(null);
                    const msgs = await apiRequest(`/api/support/messages/${activeConvId}/`);
                    setSupportMsgs(msgs);
                  }}
                  className="flex gap-2"
                >
                  <label className="flex cursor-pointer items-center justify-center rounded-xl border border-[#263238]/15 px-3 text-[#263238] hover:bg-[#FFF8ED]">
                    <Paperclip className="h-4 w-4" />
                    <input type="file" accept="image/*,.pdf,.txt" onChange={handleAdminAttachment} className="hidden" />
                  </label>
                  <input
                    value={supportReply}
                    onChange={(e) => setSupportReply(e.target.value)}
                    placeholder="Reply as Admin Support..."
                    className="flex-1 rounded-xl bg-[#FFF8ED] px-3 py-2 text-xs"
                  />
                  <button type="submit" className="rounded-xl bg-[#2E8B57] px-4 py-2 text-xs font-semibold text-white">
                    Send
                  </button>
                </form>
              </div>
            )}
          </div>
        </div>
      )}

      {/* WEBSITE SETTINGS */}
      {tab === 'settings' && settingsForm && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await apiRequest('/api/admin/settings/', { method: 'PUT', body: JSON.stringify(settingsForm) });
            notifyToast('Website settings saved', 'success');
            refreshSettingsAndCategories();
          }}
          className="mt-6 max-w-2xl rounded-2xl border border-[#263238]/10 bg-white p-6 space-y-3 text-xs"
        >
          <h3 className="font-display text-lg font-bold text-[#263238]">Website, GST &amp; Delivery Configuration</h3>
          <input
            value={settingsForm.shop_name}
            onChange={(e) => setSettingsForm({ ...settingsForm, shop_name: e.target.value })}
            placeholder="Shop Name"
            className="w-full rounded-xl border border-[#263238]/15 p-2.5"
          />
          <input
            value={settingsForm.tagline}
            onChange={(e) => setSettingsForm({ ...settingsForm, tagline: e.target.value })}
            placeholder="Tagline"
            className="w-full rounded-xl border border-[#263238]/15 p-2.5"
          />
          <div className="grid grid-cols-2 gap-3">
            <input
              value={settingsForm.support_email}
              onChange={(e) => setSettingsForm({ ...settingsForm, support_email: e.target.value })}
              placeholder="Support Email"
              className="rounded-xl border border-[#263238]/15 p-2.5"
            />
            <input
              value={settingsForm.support_phone}
              onChange={(e) => setSettingsForm({ ...settingsForm, support_phone: e.target.value })}
              placeholder="Support Phone"
              className="rounded-xl border border-[#263238]/15 p-2.5"
            />
          </div>
          <input
            value={settingsForm.shop_address}
            onChange={(e) => setSettingsForm({ ...settingsForm, shop_address: e.target.value })}
            placeholder="Shop Address"
            className="w-full rounded-xl border border-[#263238]/15 p-2.5"
          />
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <label>
              GST Rate (%)
              <input
                type="number"
                step="0.5"
                value={settingsForm.gst_rate}
                onChange={(e) => setSettingsForm({ ...settingsForm, gst_rate: Number(e.target.value) })}
                className="mt-1 w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
            </label>
            <label>
              Delivery Fee (₹)
              <input
                type="number"
                value={settingsForm.delivery_fee}
                onChange={(e) => setSettingsForm({ ...settingsForm, delivery_fee: Number(e.target.value) })}
                className="mt-1 w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
            </label>
            <label>
              Free Above (₹)
              <input
                type="number"
                value={settingsForm.free_delivery_threshold}
                onChange={(e) =>
                  setSettingsForm({ ...settingsForm, free_delivery_threshold: Number(e.target.value) })
                }
                className="mt-1 w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
            </label>
            <label>
              Low-Stock Threshold
              <input
                type="number"
                value={settingsForm.low_stock_threshold}
                onChange={(e) => setSettingsForm({ ...settingsForm, low_stock_threshold: Number(e.target.value) })}
                className="mt-1 w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
            </label>
          </div>
          <button type="submit" className="rounded-xl bg-[#2E8B57] px-6 py-3 font-semibold text-white">
            Save Website Settings
          </button>
        </form>
      )}
    </div>
  );
};
