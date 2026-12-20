import React, { useCallback, useEffect, useState } from 'react';
import {
  BellRing,
  CalendarClock,
  CheckCheck,
  CheckCircle2,
  Copy,
  CreditCard,
  Download,
  FileDown,
  Fingerprint,
  Gift,
  Heart,
  HelpCircle,
  KeyRound,
  Mail,
  MapPin,
  Package,
  Paperclip,
  Plus,
  QrCode,
  Send,
  ShieldCheck,
  Trash2,
  User as UserIcon,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { apiRequest, downloadAuthorizedFile, downloadSvgAsFile, svgToDataUrl } from '../services/api';
import { ProductCard } from './ProductCard';
import { SocialShareBar } from './SocialShareBar';

const ORDER_STEPS = [
  { key: 'PLACED', label: 'Order Placed' },
  { key: 'CONFIRMED', label: 'Confirmed' },
  { key: 'PREPARING', label: 'Preparing Food' },
  { key: 'READY_FOR_PICKUP', label: 'Ready for Pickup' },
  { key: 'OUT_FOR_DELIVERY', label: 'Out for Delivery' },
  { key: 'DELIVERED', label: 'Delivered' },
];

function bufferToBase64Url(buf) {
  const bytes = new Uint8Array(buf);
  let binary = '';
  for (let i = 0; i < bytes.byteLength; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=/g, '');
}

function base64UrlToBuffer(str) {
  let b64 = str.replace(/-/g, '+').replace(/_/g, '/');
  while (b64.length % 4) b64 += '=';
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}

export const CustomerAccountView = () => {
  const { user, wsConnected, lastOrderUpdateTick, notifyToast, setAuthModalOpen, accountTab, setAccountTab } =
    useApp();

  const [orders, setOrders] = useState([]);
  const [scheduledOrders, setScheduledOrders] = useState([]);
  const [paymentHistory, setPaymentHistory] = useState([]);
  const [wishlist, setWishlist] = useState([]);
  const [recentlyViewed, setRecentlyViewed] = useState([]);
  const [addresses, setAddresses] = useState([]);
  const [profileData, setProfileData] = useState(null);

  const [notifPrefs, setNotifPrefs] = useState({
    email_enabled: true,
    sms_enabled: true,
    whatsapp_enabled: true,
    push_enabled: true,
    marketing_consent: true,
  });
  const [dispatchLogs, setDispatchLogs] = useState([]);
  const [emailVerifyCode, setEmailVerifyCode] = useState('');
  const [issuedEmailCode, setIssuedEmailCode] = useState(null);

  // Order QR Vault & Scanner
  const [selectedQrOrder, setSelectedQrOrder] = useState(null);
  const [qrScanInput, setQrScanInput] = useState('');
  const [qrScanResult, setQrScanResult] = useState(null);

  // Referrals
  const [referralData, setReferralData] = useState(null);

  const [newAddr, setNewAddr] = useState({
    recipient_name: '',
    phone: '',
    street: '',
    city: 'Bengaluru',
    state: 'Karnataka',
    postal_code: '',
    instructions: '',
    is_default: true,
  });

  const [pwdForm, setPwdForm] = useState({ current_password: '', new_password: '' });
  const [utrInputs, setUtrInputs] = useState({});

  // Support Chat State (with attachments + read receipts)
  const [convs, setConvs] = useState([]);
  const [activeConvId, setActiveConvId] = useState(null);
  const [supportMessages, setSupportMessages] = useState([]);
  const [newTicket, setNewTicket] = useState({ subject: '', message: '' });
  const [replyText, setReplyText] = useState('');
  const [pendingAttachment, setPendingAttachment] = useState(null);

  const loadAccountData = useCallback(async () => {
    if (!user) return;
    try {
      const [ordRes, schedRes, payRes, wishRes, rvRes, profRes, convRes, prefRes, logsRes, refRes] =
        await Promise.all([
          apiRequest('/api/orders/'),
          apiRequest('/api/scheduled-orders/'),
          apiRequest('/api/payments/history/'),
          apiRequest('/api/wishlist/'),
          apiRequest('/api/recently-viewed/'),
          apiRequest('/api/accounts/profile/'),
          apiRequest('/api/support/conversations/'),
          apiRequest('/api/notifications/preferences/'),
          apiRequest('/api/notifications/logs/'),
          apiRequest('/api/referrals/'),
        ]);
      setOrders(ordRes);
      setScheduledOrders(schedRes);
      setPaymentHistory(payRes);
      setWishlist(wishRes.items);
      setRecentlyViewed(rvRes.items);
      setAddresses(profRes.addresses);
      setProfileData({ profile: profRes.profile, passkeys: profRes.passkeys, emails: profRes.emails });
      setConvs(convRes);
      if (convRes.length > 0 && !activeConvId) {
        setActiveConvId(convRes[0].id);
      }
      setNotifPrefs(prefRes);
      setDispatchLogs(logsRes);
      setReferralData(refRes);
    } catch (err) {
      console.error(err);
    }
  }, [user, activeConvId]);

  useEffect(() => {
    loadAccountData();
  }, [loadAccountData, lastOrderUpdateTick]);

  useEffect(() => {
    if (!activeConvId || !user) return;
    apiRequest(`/api/support/messages/${activeConvId}/`)
      .then((msgs) => {
        setSupportMessages(msgs);
        apiRequest(`/api/support/conversations/${activeConvId}/read/`, { method: 'POST' }).catch(() => {});
      })
      .catch(() => {});
  }, [activeConvId, user, lastOrderUpdateTick]);

  if (!user) {
    return (
      <div className="mx-auto max-w-xl px-4 py-20 text-center">
        <h2 className="font-display text-2xl font-bold text-[#263238]">Sign in to view your orders &amp; profile</h2>
        <button
          type="button"
          onClick={() => setAuthModalOpen(true)}
          className="mt-5 rounded-xl bg-[#2E8B57] px-6 py-3 text-sm font-semibold text-white"
        >
          Sign In / Register
        </button>
      </div>
    );
  }

  const handleCancelOrder = async (orderId) => {
    try {
      await apiRequest(`/api/orders/${orderId}/cancel/`, { method: 'POST' });
      notifyToast('Order cancelled & stock restored', 'info');
      loadAccountData();
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Unable to cancel order', 'error');
    }
  };

  const handleVerifyUtr = async (order) => {
    const utr = utrInputs[order.id] || '';
    try {
      await apiRequest('/api/payments/verify/', {
        method: 'POST',
        body: JSON.stringify({
          order_id: order.id,
          transaction_ref: order.payment?.transaction_ref,
          provider_utr: utr,
        }),
      });
      notifyToast('Payment verified successfully!', 'success');
      loadAccountData();
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Verification failed', 'error');
    }
  };

  const handleOpenOrderQr = async (orderId) => {
    try {
      const res = await apiRequest(`/api/qr/order/${orderId}/`);
      setSelectedQrOrder(res);
      setAccountTab('qr');
    } catch {
      notifyToast('Unable to load Order QR code', 'error');
    }
  };

  const handleScanQrSubmit = async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest('/api/qr/scan/', {
        method: 'POST',
        body: JSON.stringify({ qr_token: qrScanInput.trim() }),
      });
      if (res.order) {
        setQrScanResult(
          `Verified Order ${res.order.order_number} · Status: ${res.order.order_status} · Payment: ${res.order.payment_status} · Total: ₹${Number(res.order.total_amount).toFixed(2)}`,
        );
      } else {
        setQrScanResult(res.message || `Verified ${res.code_type} QR token.`);
      }
      notifyToast('QR code verified securely!', 'success');
    } catch (err) {
      setQrScanResult(err instanceof Error ? err.message : 'Verification rejected');
      notifyToast(err instanceof Error ? err.message : 'QR validation failed', 'error');
    }
  };

  const handleSupportAttachment = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const res = await apiRequest('/api/support/upload-attachment/', {
          method: 'POST',
          body: JSON.stringify({ data_url: reader.result, filename: file.name }),
        });
        setPendingAttachment(res);
        notifyToast(`Attached ${file.name}`, 'success');
      } catch (err) {
        notifyToast(err instanceof Error ? err.message : 'Attachment upload failed', 'error');
      }
    };
    reader.readAsDataURL(file);
  };

  const handleRegisterPasskey = async () => {
    if (!window.PublicKeyCredential || !navigator.credentials) {
      notifyToast('WebAuthn Passkeys are not available in this browser.', 'error');
      return;
    }
    try {
      const opts = await apiRequest('/api/biometric/register/options/', { method: 'POST' });

      const cred = await navigator.credentials.create({
        publicKey: {
          challenge: base64UrlToBuffer(opts.challenge),
          rp: { name: opts.rp.name },
          user: {
            id: base64UrlToBuffer(opts.user.id),
            name: opts.user.name,
            displayName: opts.user.displayName,
          },
          pubKeyCredParams: opts.pubKeyCredParams,
          authenticatorSelection: { userVerification: 'preferred' },
          timeout: 60000,
        },
      });

      if (!cred) throw new Error('Passkey setup cancelled');
      const resp = cred.response;
      const spki = typeof resp.getPublicKey === 'function' ? resp.getPublicKey() : null;

      await apiRequest('/api/biometric/register/verify/', {
        method: 'POST',
        body: JSON.stringify({
          challenge: opts.challenge,
          credential_id: bufferToBase64Url(cred.rawId),
          client_data_json: bufferToBase64Url(resp.clientDataJSON),
          public_key_spki: spki ? bufferToBase64Url(spki) : 'webauthn-attestation',
          device_name: navigator.platform || 'Registered Passkey',
        }),
      });
      notifyToast('Biometric passkey registered!', 'success');
      loadAccountData();
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Passkey registration failed', 'error');
    }
  };

  const tabs = [
    { id: 'orders', label: 'Orders', icon: Package },
    { id: 'scheduled', label: 'Scheduled', icon: CalendarClock },
    { id: 'payments', label: 'Payments', icon: CreditCard },
    { id: 'qr', label: 'QR Vault', icon: QrCode },
    { id: 'referrals', label: 'Referrals', icon: Gift },
    { id: 'wishlist', label: 'Wishlist', icon: Heart },
    { id: 'addresses', label: 'Addresses', icon: MapPin },
    { id: 'profile', label: 'Profile & Alerts', icon: UserIcon },
    { id: 'support', label: 'Support', icon: HelpCircle },
  ];

  return (
    <div className="mx-auto max-w-[1440px] px-4 py-8 sm:px-8">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#263238]/10 pb-5">
        <div>
          <h1 className="font-display text-3xl font-bold text-[#263238]">Customer Hub</h1>
          <p className="mt-1 text-xs text-[#263238]/70">
            Signed in as {user.full_name} ({user.email}) · Django REST API{' '}
            <span className={wsConnected ? 'font-semibold text-[#2E8B57]' : 'text-[#FF8C42]'}>
              {wsConnected ? 'Live' : 'Syncing'}
            </span>
          </p>
        </div>

        <div className="flex flex-wrap gap-1.5 rounded-xl border border-[#263238]/10 bg-white p-1">
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setAccountTab(t.id)}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold transition-colors whitespace-nowrap shrink-0 ${
                accountTab === t.id ? 'bg-[#2E8B57] text-white' : 'text-[#263238]/70 hover:text-[#263238]'
              }`}
            >
              <t.icon className="h-3.5 w-3.5" />
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* TAB 1: ORDERS & LIVE TRACKING */}
      {accountTab === 'orders' && (
        <div className="mt-6 space-y-6">
          {orders.length === 0 ? (
            <div className="rounded-2xl border border-[#263238]/10 bg-white p-12 text-center">
              <p className="font-display text-lg font-bold text-[#263238]">No orders placed yet</p>
              <p className="mt-1 text-xs text-[#263238]/70">Your live order tracker, QR codes, and invoices will appear here.</p>
            </div>
          ) : (
            orders.map((ord) => {
              const currentStepIdx = ORDER_STEPS.findIndex((s) => s.key === ord.order_status);
              const canCancel = !['OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED'].includes(ord.order_status);

              return (
                <div key={ord.id} className="rounded-2xl border border-[#263238]/10 bg-white p-6 shadow-xs">
                  <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#263238]/10 pb-4">
                    <div>
                      <p className="font-mono text-sm font-bold text-[#263238]">{ord.order_number}</p>
                      <p className="mt-0.5 text-xs text-[#263238]/65">
                        Placed {new Date(ord.created_at).toLocaleString()} · Payment: {ord.payment_method} (
                        <span className="font-semibold">{ord.payment_status}</span>)
                        {ord.delivery_staff_name ? ` · Rider: ${ord.delivery_staff_name}` : ''}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-lg font-bold text-[#263238] tabular-nums">
                        ₹{Number(ord.total_amount).toFixed(2)}
                      </span>
                      <button
                        type="button"
                        onClick={() => handleOpenOrderQr(ord.id)}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-[#263238]/15 px-3 py-2 text-xs font-semibold text-[#263238] hover:bg-[#FFF8ED]"
                      >
                        <QrCode className="h-3.5 w-3.5 text-[#2E8B57]" /> Order QR
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          downloadAuthorizedFile(`/api/invoices/${ord.id}/pdf/`, `INV-${ord.order_number}.pdf`)
                        }
                        className="inline-flex items-center gap-1.5 rounded-xl border border-[#263238]/15 px-3 py-2 text-xs font-semibold text-[#263238] hover:bg-[#FFF8ED]"
                      >
                        <FileDown className="h-3.5 w-3.5 text-[#2E8B57]" /> Invoice PDF
                      </button>
                      {canCancel && (
                        <button
                          type="button"
                          onClick={() => handleCancelOrder(ord.id)}
                          className="rounded-xl border border-red-200 px-3 py-2 text-xs font-semibold text-red-600 hover:bg-red-50"
                        >
                          Cancel Order
                        </button>
                      )}
                    </div>
                  </div>

                  {ord.order_status === 'CANCELLED' ? (
                    <div className="my-4 rounded-xl bg-red-50 p-3 text-xs font-semibold text-red-700">
                      Order Cancelled — Stock restored {ord.payment_status === 'REFUNDED' ? 'and refund processed.' : '.'}
                    </div>
                  ) : (
                    <div className="my-5 grid grid-cols-2 gap-2 sm:grid-cols-6">
                      {ORDER_STEPS.map((st, idx) => {
                        const reached = idx <= currentStepIdx;
                        return (
                          <div
                            key={st.key}
                            className={`rounded-xl border p-2.5 text-center text-[11px] font-semibold transition-colors ${
                              reached
                                ? 'border-[#2E8B57] bg-[#2E8B57]/10 text-[#2E8B57]'
                                : 'border-[#263238]/10 bg-[#FFF8ED] text-[#263238]/50'
                            }`}
                          >
                            <CheckCircle2
                              className={`mx-auto mb-1 h-4 w-4 ${reached ? 'text-[#2E8B57]' : 'text-[#263238]/25'}`}
                            />
                            {st.label}
                          </div>
                        );
                      })}
                    </div>
                  )}

                  {ord.payment_method !== 'COD' && ord.payment_status === 'PENDING' && ord.order_status !== 'CANCELLED' && (
                    <div className="mb-4 flex flex-wrap items-center gap-2 rounded-xl bg-[#FFF8ED] p-3 text-xs">
                      <span className="font-semibold text-[#263238]">
                        Pending {ord.payment_method} Verification ({ord.payment?.transaction_ref}):
                      </span>
                      <input
                        placeholder="Enter 6+ char UTR / Ref ID"
                        value={utrInputs[ord.id] || ''}
                        onChange={(e) => setUtrInputs({ ...utrInputs, [ord.id]: e.target.value })}
                        className="rounded-lg border border-[#263238]/15 bg-white px-2.5 py-1.5 font-mono text-xs"
                      />
                      <button
                        type="button"
                        onClick={() => handleVerifyUtr(ord)}
                        className="rounded-lg bg-[#2E8B57] px-3 py-1.5 font-semibold text-white"
                      >
                        Verify Payment
                      </button>
                    </div>
                  )}

                  <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                    <div className="md:col-span-2 space-y-2">
                      {ord.items.map((it) => (
                        <div key={it.id} className="flex items-center justify-between text-xs">
                          <div className="flex items-center gap-2.5">
                            <img
                              src={it.product_image}
                              alt={it.product_name}
                              referrerPolicy="no-referrer"
                              className="h-10 w-12 rounded-lg object-cover bg-[#FFF8ED]"
                            />
                            <span>
                              <strong className="text-[#263238]">{it.product_name}</strong> × {it.quantity}
                            </span>
                          </div>
                          <span className="font-mono font-semibold tabular-nums">₹{it.line_total.toFixed(2)}</span>
                        </div>
                      ))}
                    </div>

                    <div className="rounded-xl bg-[#FFF8ED] p-3 text-xs text-[#263238]/80">
                      <p className="font-semibold text-[#263238]">Delivery Address</p>
                      <p className="mt-1">
                        {ord.address.recipient_name} · {ord.address.phone}
                      </p>
                      <p>
                        {ord.address.street}, {ord.address.city} - {ord.address.postal_code}
                      </p>
                      <p className="mt-2 font-mono text-[11px] text-[#263238]/70">
                        GST ({ord.gst_rate}%): ₹{Number(ord.gst_amount).toFixed(2)} · Delivery: ₹
                        {Number(ord.delivery_fee).toFixed(2)}
                      </p>
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>
      )}

      {/* TAB 2: SCHEDULED & RECURRING ORDERS */}
      {accountTab === 'scheduled' && (
        <div className="mt-6 space-y-4">
          <div className="rounded-2xl border border-[#263238]/10 bg-white p-5">
            <h2 className="font-display text-xl font-bold text-[#263238]">Scheduled &amp; Recurring Meals</h2>
            <p className="mt-1 text-xs text-[#263238]/70">
              Schedule Breakfast, Lunch, Evening Snacks, or Dinner inside your Cart Checkout Drawer, or pause/cancel
              upcoming recurring plans below.
            </p>
          </div>
          {scheduledOrders.length === 0 ? (
            <div className="rounded-2xl border border-[#263238]/10 bg-white p-10 text-center text-xs text-[#263238]/65">
              No scheduled or recurring deliveries yet. Add items to your basket and choose &quot;Schedule / Recurring&quot; at checkout.
            </div>
          ) : (
            scheduledOrders.map((s) => (
              <div key={s.id} className="rounded-2xl border border-[#263238]/10 bg-white p-5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-display text-base font-bold text-[#263238]">
                      {s.meal_slot} · {s.scheduled_date} ({s.time_window})
                    </p>
                    <p className="mt-0.5 text-[#263238]/65">
                      Recurrence: <strong className="uppercase">{s.recurrence}</strong> · Status:{' '}
                      <strong className="text-[#2E8B57]">{s.status}</strong> · ₹{Number(s.total_amount).toFixed(2)}
                    </p>
                  </div>
                  {!['DISPATCHED', 'CANCELLED'].includes(s.status) && (
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={async () => {
                          await apiRequest(`/api/scheduled-orders/${s.id}/`, {
                            method: 'PUT',
                            body: JSON.stringify({ status: s.status === 'PAUSED' ? 'SCHEDULED' : 'PAUSED' }),
                          });
                          notifyToast(s.status === 'PAUSED' ? 'Schedule resumed' : 'Schedule paused', 'info');
                          loadAccountData();
                        }}
                        className="rounded-xl border border-[#263238]/15 px-3 py-1.5 font-semibold"
                      >
                        {s.status === 'PAUSED' ? 'Resume' : 'Pause'}
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          await apiRequest(`/api/scheduled-orders/${s.id}/`, { method: 'DELETE' });
                          notifyToast('Scheduled order cancelled', 'info');
                          loadAccountData();
                        }}
                        className="rounded-xl border border-red-200 px-3 py-1.5 font-semibold text-red-600"
                      >
                        Cancel
                      </button>
                    </div>
                  )}
                </div>
                <div className="mt-3 flex flex-wrap gap-2 text-[11px] text-[#263238]/75">
                  {s.items.map((it, idx) => (
                    <span key={idx} className="rounded-lg bg-[#FFF8ED] px-2.5 py-1">
                      {it.name} × {it.quantity}
                    </span>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {/* TAB 3: PAYMENTS & RECEIPTS */}
      {accountTab === 'payments' && (
        <div className="mt-6 rounded-2xl border border-[#263238]/10 bg-white p-5 overflow-x-auto">
          <h2 className="mb-4 font-display text-xl font-bold text-[#263238]">Payments &amp; Official PDF Receipts</h2>
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[#263238]/10 text-[#263238]/60">
                <th className="py-2">Order #</th>
                <th className="py-2">Receipt #</th>
                <th className="py-2">Method</th>
                <th className="py-2">Reference</th>
                <th className="py-2">Amount</th>
                <th className="py-2">Status</th>
                <th className="py-2">Receipt</th>
              </tr>
            </thead>
            <tbody>
              {paymentHistory.map((p) => (
                <tr key={p.id} className="border-b border-[#263238]/6">
                  <td className="py-2.5 font-mono font-semibold">{p.order_number}</td>
                  <td className="py-2.5 font-mono">{p.receipt_number || `RCPT-${p.order_number}`}</td>
                  <td className="py-2.5">{p.method}</td>
                  <td className="py-2.5 font-mono text-[11px]">{p.transaction_ref}</td>
                  <td className="py-2.5 font-mono font-semibold tabular-nums">₹{Number(p.amount).toFixed(2)}</td>
                  <td className="py-2.5 font-semibold text-[#2E8B57]">{p.status}</td>
                  <td className="py-2.5">
                    <button
                      type="button"
                      onClick={() =>
                        downloadAuthorizedFile(
                          `/api/payments/${p.id}/receipt/`,
                          `${p.receipt_number || `RCPT-${p.order_number}`}.pdf`,
                        )
                      }
                      className="inline-flex items-center gap-1 rounded-lg border border-[#263238]/15 px-2.5 py-1 font-semibold hover:bg-[#FFF8ED]"
                    >
                      <FileDown className="h-3.5 w-3.5 text-[#FF8C42]" /> PDF Receipt
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* TAB 4: ORDER QR CODES & SCANNER */}
      {accountTab === 'qr' && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-6 rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-4">
            <h2 className="font-display text-lg font-bold text-[#263238]">Your Order QR Codes</h2>
            <div className="space-y-2 max-h-72 overflow-y-auto">
              {orders.map((ord) => (
                <div key={ord.id} className="flex items-center justify-between rounded-xl bg-[#FFF8ED] p-3 text-xs">
                  <div>
                    <p className="font-mono font-bold text-[#263238]">{ord.order_number}</p>
                    <p className="text-[11px] text-[#263238]/65">
                      {ord.order_status} · {ord.payment_status}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleOpenOrderQr(ord.id)}
                    className="rounded-lg bg-[#2E8B57] px-3 py-1.5 font-semibold text-white"
                  >
                    View QR
                  </button>
                </div>
              ))}
            </div>
            {selectedQrOrder && (
              <div className="rounded-2xl border border-[#263238]/10 bg-[#FFF8ED] p-4 text-center space-y-2">
                <p className="font-mono text-xs font-bold text-[#263238]">{selectedQrOrder.order_number}</p>
                <img
                  src={svgToDataUrl(selectedQrOrder.qr_svg)}
                  alt="Order Verification QR"
                  className="mx-auto h-40 w-40 rounded-xl bg-white p-1.5"
                />
                <p className="break-all font-mono text-[10px] text-[#263238]/65">{selectedQrOrder.qr_token}</p>
                <button
                  type="button"
                  onClick={() =>
                    downloadSvgAsFile(selectedQrOrder.qr_svg, `${selectedQrOrder.order_number}-QR.svg`)
                  }
                  className="inline-flex items-center gap-1.5 rounded-xl bg-[#263238] px-4 py-2 text-xs font-semibold text-white"
                >
                  <Download className="h-3.5 w-3.5" /> Download QR SVG
                </button>
              </div>
            )}
          </div>

          <form onSubmit={handleScanQrSubmit} className="lg:col-span-6 rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3 text-xs h-fit">
            <h2 className="font-display text-lg font-bold text-[#263238] flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-[#2E8B57]" /> Verify / Scan QR Token
            </h2>
            <p className="text-[#263238]/70">
              Paste any HarvestBasket Order, Menu, or Table QR token to verify its HMAC signature and inspect live status.
            </p>
            <input
              required
              value={qrScanInput}
              onChange={(e) => setQrScanInput(e.target.value)}
              placeholder="Paste QR token (e.g. HBQR-ORDER-...)"
              className="w-full rounded-xl border border-[#263238]/15 p-3 font-mono text-xs"
            />
            <button type="submit" className="w-full rounded-xl bg-[#2E8B57] py-2.5 font-semibold text-white">
              Validate QR Signature
            </button>
            {qrScanResult && (
              <div className="rounded-xl bg-[#FFF8ED] p-3 font-medium text-[#263238]">{qrScanResult}</div>
            )}
          </form>
        </div>
      )}

      {/* TAB 5: REFERRALS & SOCIAL REWARDS */}
      {accountTab === 'referrals' && referralData && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-5 rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-4 text-xs">
            <h2 className="font-display text-xl font-bold text-[#263238]">Invite Friends &amp; Earn Rewards</h2>
            <p className="text-[#263238]/75">
              Earn <strong>50 Reward Points</strong> every time a referred friend completes their first HarvestBasket order.
            </p>
            <div className="rounded-xl bg-[#FFF8ED] p-4 flex items-center justify-between">
              <div>
                <p className="text-[11px] text-[#263238]/65">Your Referral Code</p>
                <p className="font-mono text-xl font-extrabold text-[#2E8B57]">{referralData.referral_code}</p>
              </div>
              <div className="text-right">
                <p className="text-[11px] text-[#263238]/65">Reward Balance</p>
                <p className="font-mono text-xl font-extrabold text-[#FF8C42]">{referralData.reward_points} pts</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                navigator.clipboard?.writeText(`${window.location.origin}${referralData.share_url}`);
                notifyToast('Referral invite URL copied!', 'success');
              }}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#263238] py-2.5 font-semibold text-white"
            >
              <Copy className="h-4 w-4" /> Copy Personal Invite Link
            </button>
            <SocialShareBar
              targetType="menu"
              targetId="referral-invite"
              title={`Join me on HarvestBasket with code ${referralData.referral_code} for fresh 3D meals!`}
            />
          </div>

          <div className="lg:col-span-7 rounded-2xl border border-[#263238]/10 bg-white p-5 text-xs">
            <h3 className="font-display text-lg font-bold text-[#263238]">Referral Activity</h3>
            {referralData.referrals.length === 0 ? (
              <p className="mt-3 text-[#263238]/65">Share your invite link to start tracking referral visits, signups, and rewards.</p>
            ) : (
              <div className="mt-3 space-y-2">
                {referralData.referrals.map((r) => (
                  <div key={r.id} className="flex items-center justify-between rounded-xl bg-[#FFF8ED] p-3">
                    <div>
                      <p className="font-semibold text-[#263238]">
                        {r.referred_name || 'Referral Link Visitor'} · {r.status}
                      </p>
                      <p className="text-[11px] text-[#263238]/60">Visits: {r.visit_count}</p>
                    </div>
                    <span className="font-mono font-bold text-[#2E8B57]">+{r.reward_amount} pts</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 6: WISHLIST & RECENTLY VIEWED */}
      {accountTab === 'wishlist' && (
        <div className="mt-6 space-y-10">
          <section>
            <h2 className="font-display text-xl font-bold text-[#263238]">Saved Wishlist ({wishlist.length})</h2>
            {wishlist.length === 0 ? (
              <p className="mt-3 text-xs text-[#263238]/65">Tap the heart icon on any dish to save it here.</p>
            ) : (
              <div className="mt-4 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
                {wishlist.map((p) => (
                  <ProductCard key={p.id} product={p} />
                ))}
              </div>
            )}
          </section>

          <section>
            <h2 className="font-display text-xl font-bold text-[#263238]">
              Recently Viewed Dishes ({recentlyViewed.length})
            </h2>
            {recentlyViewed.length === 0 ? (
              <p className="mt-3 text-xs text-[#263238]/65">Open any dish details modal to track recently viewed items.</p>
            ) : (
              <div className="mt-4 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
                {recentlyViewed.map((p) => (
                  <ProductCard key={p.id} product={p} />
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      {/* TAB 7: ADDRESSES */}
      {accountTab === 'addresses' && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-7 space-y-3">
            {addresses.map((addr) => (
              <div key={addr.id} className="flex items-start justify-between rounded-2xl border border-[#263238]/10 bg-white p-4 text-xs">
                <div>
                  <p className="font-bold text-[#263238]">
                    {addr.recipient_name} · {addr.phone}{' '}
                    {addr.is_default ? <span className="text-[#2E8B57]">(Default)</span> : null}
                  </p>
                  <p className="mt-1 text-[#263238]/75">
                    {addr.street}, {addr.city}, {addr.state} - {addr.postal_code}
                  </p>
                  {addr.instructions && <p className="mt-1 text-[#263238]/60">Note: {addr.instructions}</p>}
                </div>
                <div className="flex items-center gap-2">
                  {!addr.is_default && (
                    <button
                      type="button"
                      onClick={async () => {
                        await apiRequest(`/api/accounts/addresses/${addr.id}/`, {
                          method: 'PUT',
                          body: JSON.stringify({ ...addr, is_default: true }),
                        });
                        loadAccountData();
                      }}
                      className="rounded-lg border border-[#263238]/15 px-2.5 py-1 text-[11px] font-semibold"
                    >
                      Set Default
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={async () => {
                      await apiRequest(`/api/accounts/addresses/${addr.id}/`, { method: 'DELETE' });
                      loadAccountData();
                    }}
                    className="p-1.5 text-red-500 hover:bg-red-50 rounded-lg"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              await apiRequest('/api/accounts/addresses/', {
                method: 'POST',
                body: JSON.stringify(newAddr),
              });
              notifyToast('Delivery address saved', 'success');
              setNewAddr({
                recipient_name: '',
                phone: '',
                street: '',
                city: 'Bengaluru',
                state: 'Karnataka',
                postal_code: '',
                instructions: '',
                is_default: false,
              });
              loadAccountData();
            }}
            className="lg:col-span-5 rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3 text-xs"
          >
            <h3 className="font-display text-base font-bold text-[#263238] flex items-center gap-1.5">
              <Plus className="h-4 w-4 text-[#2E8B57]" /> Add Delivery Address
            </h3>
            <input
              required
              placeholder="Recipient Name"
              value={newAddr.recipient_name}
              onChange={(e) => setNewAddr({ ...newAddr, recipient_name: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <input
              required
              placeholder="Phone Number"
              value={newAddr.phone}
              onChange={(e) => setNewAddr({ ...newAddr, phone: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <input
              required
              placeholder="Street / Apartment"
              value={newAddr.street}
              onChange={(e) => setNewAddr({ ...newAddr, street: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <div className="grid grid-cols-3 gap-2">
              <input
                required
                placeholder="City"
                value={newAddr.city}
                onChange={(e) => setNewAddr({ ...newAddr, city: e.target.value })}
                className="rounded-xl border border-[#263238]/15 p-2.5"
              />
              <input
                required
                placeholder="State"
                value={newAddr.state}
                onChange={(e) => setNewAddr({ ...newAddr, state: e.target.value })}
                className="rounded-xl border border-[#263238]/15 p-2.5"
              />
              <input
                required
                placeholder="PIN Code"
                value={newAddr.postal_code}
                onChange={(e) => setNewAddr({ ...newAddr, postal_code: e.target.value })}
                className="rounded-xl border border-[#263238]/15 p-2.5"
              />
            </div>
            <input
              placeholder="Delivery instructions"
              value={newAddr.instructions}
              onChange={(e) => setNewAddr({ ...newAddr, instructions: e.target.value })}
              className="w-full rounded-xl border border-[#263238]/15 p-2.5"
            />
            <button type="submit" className="w-full rounded-xl bg-[#2E8B57] py-2.5 font-semibold text-white">
              Save Address
            </button>
          </form>
        </div>
      )}

      {/* TAB 8: PROFILE, NOTIFICATION PREFERENCES, PASSKEYS & MULTI-CHANNEL LOGS */}
      {accountTab === 'profile' && profileData && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="space-y-5">
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                await apiRequest('/api/accounts/profile/', {
                  method: 'PUT',
                  body: JSON.stringify(profileData.profile),
                });
                notifyToast('Profile updated', 'success');
              }}
              className="rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3 text-xs"
            >
              <div className="flex items-center justify-between">
                <h3 className="font-display text-base font-bold text-[#263238]">Personal Details</h3>
                <span
                  className={`font-semibold ${
                    profileData.profile.email_verified ? 'text-[#2E8B57]' : 'text-[#FF8C42]'
                  }`}
                >
                  {profileData.profile.email_verified ? 'Email Verified ✓' : 'Unverified Email'}
                </span>
              </div>
              <input
                value={profileData.profile.full_name}
                onChange={(e) =>
                  setProfileData({
                    ...profileData,
                    profile: { ...profileData.profile, full_name: e.target.value },
                  })
                }
                className="w-full rounded-xl border border-[#263238]/15 p-2.5"
                placeholder="Full Name"
              />
              <input
                value={profileData.profile.phone}
                onChange={(e) =>
                  setProfileData({
                    ...profileData,
                    profile: { ...profileData.profile, phone: e.target.value },
                  })
                }
                className="w-full rounded-xl border border-[#263238]/15 p-2.5"
                placeholder="Phone"
              />
              <select
                value={profileData.profile.dietary_pref}
                onChange={(e) =>
                  setProfileData({
                    ...profileData,
                    profile: { ...profileData.profile, dietary_pref: e.target.value },
                  })
                }
                className="w-full rounded-xl border border-[#263238]/15 p-2.5"
              >
                <option value="all">All Dishes (Veg & Non-Veg)</option>
                <option value="veg">Vegetarian Only</option>
                <option value="non_veg">Non-Vegetarian</option>
              </select>
              <button type="submit" className="w-full rounded-xl bg-[#2E8B57] py-2.5 font-semibold text-white">
                Update Profile
              </button>
            </form>

            {!profileData.profile.email_verified && (
              <div className="rounded-2xl border border-[#FF8C42]/30 bg-white p-4 space-y-2.5 text-xs">
                <p className="font-bold text-[#263238]">Verify Account Email</p>
                <button
                  type="button"
                  onClick={async () => {
                    const res = await apiRequest('/api/accounts/verify-email/', {
                      method: 'POST',
                      body: JSON.stringify({}),
                    });
                    if (res.preview_code) {
                      setIssuedEmailCode(res.preview_code);
                      setEmailVerifyCode(res.preview_code);
                    }
                    notifyToast('Verification code dispatched to your email outbox!', 'info');
                  }}
                  className="w-full rounded-xl bg-[#FF8C42] py-2 font-semibold text-white"
                >
                  Send 6-Digit Verification Code
                </button>
                {issuedEmailCode && (
                  <p className="font-mono text-[11px] text-[#2E8B57]">Preview Code: {issuedEmailCode}</p>
                )}
                <div className="flex gap-2">
                  <input
                    value={emailVerifyCode}
                    onChange={(e) => setEmailVerifyCode(e.target.value)}
                    placeholder="Enter 6-digit code"
                    className="flex-1 rounded-xl border border-[#263238]/15 p-2 font-mono"
                  />
                  <button
                    type="button"
                    onClick={async () => {
                      await apiRequest('/api/accounts/verify-email/', {
                        method: 'POST',
                        body: JSON.stringify({ verification_code: emailVerifyCode }),
                      });
                      notifyToast('Email verified!', 'success');
                      loadAccountData();
                    }}
                    className="rounded-xl bg-[#2E8B57] px-3 py-2 font-semibold text-white"
                  >
                    Verify
                  </button>
                </div>
              </div>
            )}

            {/* Notification Preferences & Consent */}
            <div className="rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3 text-xs">
              <h3 className="font-display text-base font-bold text-[#263238] flex items-center gap-1.5">
                <BellRing className="h-4 w-4 text-[#2E8B57]" /> Notification Channels &amp; Consent
              </h3>
              {[
                { key: 'email_enabled', label: 'Email Notifications (Orders, Invoices & QR)' },
                { key: 'sms_enabled', label: 'SMS Alerts (Dispatch & Delivery)' },
                { key: 'whatsapp_enabled', label: 'WhatsApp Business Order Updates' },
                { key: 'push_enabled', label: 'Real-Time Browser Push Notifications' },
                { key: 'marketing_consent', label: 'Promotional Offers & Event Consent' },
              ].map((item) => (
                <label key={item.key} className="flex items-center justify-between gap-2 cursor-pointer">
                  <span>{item.label}</span>
                  <input
                    type="checkbox"
                    checked={Boolean(notifPrefs[item.key])}
                    onChange={(e) =>
                      setNotifPrefs((prev) => ({ ...prev, [item.key]: e.target.checked }))
                    }
                    className="accent-[#2E8B57] h-4 w-4"
                  />
                </label>
              ))}
              <div className="flex gap-2 pt-1">
                <button
                  type="button"
                  onClick={async () => {
                    await apiRequest('/api/notifications/preferences/', {
                      method: 'PUT',
                      body: JSON.stringify(notifPrefs),
                    });
                    if (notifPrefs.push_enabled && typeof Notification !== 'undefined' && Notification.permission === 'default') {
                      Notification.requestPermission().catch(() => {});
                    }
                    notifyToast('Notification preferences saved', 'success');
                  }}
                  className="flex-1 rounded-xl bg-[#2E8B57] py-2 font-semibold text-white"
                >
                  Save Preferences
                </button>
              </div>
            </div>
          </div>

          <div className="space-y-5">
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                try {
                  await apiRequest('/api/accounts/change-password/', {
                    method: 'POST',
                    body: JSON.stringify(pwdForm),
                  });
                  notifyToast('Password changed securely', 'success');
                  setPwdForm({ current_password: '', new_password: '' });
                } catch (err) {
                  notifyToast(err instanceof Error ? err.message : 'Failed', 'error');
                }
              }}
              className="rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3 text-xs"
            >
              <h3 className="font-display text-base font-bold text-[#263238] flex items-center gap-1.5">
                <KeyRound className="h-4 w-4 text-[#FF8C42]" /> Change Password
              </h3>
              <input
                type="password"
                required
                placeholder="Current Password"
                value={pwdForm.current_password}
                onChange={(e) => setPwdForm({ ...pwdForm, current_password: e.target.value })}
                className="w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
              <input
                type="password"
                required
                minLength={8}
                placeholder="New Password (8+ chars)"
                value={pwdForm.new_password}
                onChange={(e) => setPwdForm({ ...pwdForm, new_password: e.target.value })}
                className="w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
              <button type="submit" className="w-full rounded-xl bg-[#263238] py-2.5 font-semibold text-white">
                Save New Password
              </button>
            </form>

            <div className="rounded-2xl border border-[#263238]/10 bg-white p-5 space-y-3 text-xs">
              <h3 className="font-display text-base font-bold text-[#263238] flex items-center gap-1.5">
                <Fingerprint className="h-4 w-4 text-[#2E8B57]" /> Biometric Passkeys (WebAuthn)
              </h3>
              <p className="text-[#263238]/70">
                Cryptographic public-key authentication using device fingerprint or face unlock.
              </p>
              <button
                type="button"
                onClick={handleRegisterPasskey}
                className="w-full rounded-xl bg-[#2E8B57] py-2.5 font-semibold text-white"
              >
                Register New Passkey
              </button>
              {profileData.passkeys.map((pk) => (
                <div key={pk.id} className="flex items-center justify-between rounded-xl bg-[#FFF8ED] p-2.5">
                  <span className="font-semibold">{pk.device_name}</span>
                  <button
                    type="button"
                    onClick={async () => {
                      await apiRequest(`/api/biometric/${pk.id}/`, { method: 'DELETE' });
                      loadAccountData();
                    }}
                    className="text-red-600"
                  >
                    Remove
                  </button>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-[#263238]/10 bg-white p-5 text-xs space-y-4">
            <div>
              <h3 className="font-display text-base font-bold text-[#263238] flex items-center gap-1.5">
                <Mail className="h-4 w-4 text-[#2E8B57]" /> Email, SMS &amp; WhatsApp History
              </h3>
              <p className="mt-1 text-[11px] text-[#263238]/60">
                Multi-channel order confirmations, QR codes, receipts, and reminders dispatched for your account.
              </p>
              <div className="mt-3 space-y-2 max-h-60 overflow-y-auto">
                {dispatchLogs.slice(0, 12).map((dl) => (
                  <div key={dl.id} className="rounded-xl bg-[#FFF8ED] p-2.5">
                    <div className="flex items-center justify-between text-[10px] font-bold uppercase text-[#2E8B57]">
                      <span>{dl.channel}</span>
                      <span>{dl.status}</span>
                    </div>
                    <p className="font-semibold text-[#263238]">{dl.title}</p>
                    <p className="text-[#263238]/75">{dl.message}</p>
                  </div>
                ))}
                {profileData.emails.map((em) => (
                  <div key={`em-${em.id}`} className="rounded-xl border border-[#263238]/10 p-2.5">
                    <p className="font-semibold text-[#263238]">{em.subject}</p>
                    <p className="mt-1 text-[#263238]/75">{em.body}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB 9: CUSTOMER SUPPORT CHAT WITH ATTACHMENTS & READ RECEIPTS */}
      {accountTab === 'support' && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-4 space-y-4">
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                const res = await apiRequest('/api/support/conversations/', {
                  method: 'POST',
                  body: JSON.stringify(newTicket),
                });
                setNewTicket({ subject: '', message: '' });
                setActiveConvId(res.id);
                loadAccountData();
              }}
              className="rounded-2xl border border-[#263238]/10 bg-white p-4 space-y-2.5 text-xs"
            >
              <p className="font-bold text-[#263238]">New Support Conversation</p>
              <input
                required
                placeholder="Subject (e.g. Missing item / Address update)"
                value={newTicket.subject}
                onChange={(e) => setNewTicket({ ...newTicket, subject: e.target.value })}
                className="w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
              <textarea
                required
                rows={2}
                placeholder="Describe your request for our Admin Support team..."
                value={newTicket.message}
                onChange={(e) => setNewTicket({ ...newTicket, message: e.target.value })}
                className="w-full rounded-xl border border-[#263238]/15 p-2.5"
              />
              <button type="submit" className="w-full rounded-xl bg-[#2E8B57] py-2 font-semibold text-white">
                Start Support Thread
              </button>
            </form>

            <div className="space-y-2">
              {convs.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setActiveConvId(c.id)}
                  className={`w-full rounded-2xl border p-3.5 text-left text-xs ${
                    activeConvId === c.id ? 'border-[#2E8B57] bg-white' : 'border-[#263238]/10 bg-white/60'
                  }`}
                >
                  <p className="font-semibold text-[#263238]">{c.subject}</p>
                  <p className="mt-1 text-[11px] text-[#263238]/60">Status: {c.status}</p>
                </button>
              ))}
            </div>
          </div>

          <div className="lg:col-span-8 flex h-[480px] flex-col rounded-2xl border border-[#263238]/10 bg-white">
            <div className="border-b border-[#263238]/10 px-5 py-3 text-sm font-bold text-[#263238]">
              Live Customer Care (Timestamps, Attachments &amp; Read Receipts)
            </div>
            <div className="flex-1 space-y-3 overflow-y-auto p-5 text-xs">
              {supportMessages.map((m) => (
                <div key={m.id} className={`flex flex-col ${m.sender_role === 'admin' ? 'items-start' : 'items-end'}`}>
                  <span className="mb-1 flex items-center gap-1.5 text-[10px] text-[#263238]/55">
                    <span>
                      {m.sender_name} ({m.sender_role}) · {new Date(m.created_at).toLocaleTimeString()}
                    </span>
                    {m.sender_role !== 'admin' && (
                      <span className="inline-flex items-center gap-0.5 text-[#2E8B57]">
                        <CheckCheck className="h-3 w-3" /> {m.read_at ? 'Read' : m.delivery_status || 'Delivered'}
                      </span>
                    )}
                  </span>
                  <div
                    className={`max-w-[75%] whitespace-pre-line rounded-2xl px-4 py-2.5 ${
                      m.sender_role === 'admin' ? 'bg-[#FFF8ED] text-[#263238]' : 'bg-[#2E8B57] text-white'
                    }`}
                  >
                    {m.message}
                    {m.attachment_url && (
                      <div className="mt-2">
                        {m.attachment_url.match(/\.(png|jpg|jpeg|webp)$/i) ? (
                          <img
                            src={m.attachment_url}
                            alt={m.attachment_name || 'Attachment'}
                            className="max-h-36 rounded-lg border border-white/20 object-cover"
                          />
                        ) : (
                          <a
                            href={m.attachment_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="underline font-semibold"
                          >
                            Download {m.attachment_name || 'Attachment'}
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
                {pendingAttachment && (
                  <div className="flex items-center justify-between rounded-lg bg-[#FFF8ED] px-3 py-1.5 text-[11px]">
                    <span>Attached: {pendingAttachment.attachment_name}</span>
                    <button type="button" onClick={() => setPendingAttachment(null)} className="text-red-600 font-semibold">
                      Remove
                    </button>
                  </div>
                )}
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    if (!replyText.trim() && !pendingAttachment) return;
                    await apiRequest('/api/support/messages/', {
                      method: 'POST',
                      body: JSON.stringify({
                        conversation_id: activeConvId,
                        message: replyText,
                        ...(pendingAttachment || {}),
                      }),
                    });
                    setReplyText('');
                    setPendingAttachment(null);
                    const msgs = await apiRequest(`/api/support/messages/${activeConvId}/`);
                    setSupportMessages(msgs);
                  }}
                  className="flex gap-2"
                >
                  <label className="flex cursor-pointer items-center justify-center rounded-xl border border-[#263238]/15 px-3 text-[#263238] hover:bg-[#FFF8ED]">
                    <Paperclip className="h-4 w-4" />
                    <input type="file" accept="image/*,.pdf,.txt" onChange={handleSupportAttachment} className="hidden" />
                  </label>
                  <input
                    value={replyText}
                    onChange={(e) => setReplyText(e.target.value)}
                    placeholder="Write a message or attach a photo..."
                    className="flex-1 rounded-xl bg-[#FFF8ED] px-3 py-2 text-xs focus:outline-none"
                  />
                  <button type="submit" className="rounded-xl bg-[#2E8B57] px-4 py-2 text-xs font-semibold text-white">
                    <Send className="h-4 w-4" />
                  </button>
                </form>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
