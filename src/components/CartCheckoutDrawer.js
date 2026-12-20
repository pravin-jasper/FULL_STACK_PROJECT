import React, { useEffect, useState } from 'react';
import {
  CalendarClock,
  CheckCircle2,
  CreditCard,
  Download,
  FileDown,
  MapPin,
  Minus,
  Plus,
  QrCode,
  ShieldCheck,
  Tag,
  Trash2,
  X,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { apiRequest, downloadAuthorizedFile, downloadSvgAsFile, svgToDataUrl } from '../services/api';

function makeIdempotencyKey() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `idem_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
}

export const CartCheckoutDrawer = () => {
  const {
    user,
    cart,
    cartDrawerOpen,
    setCartDrawerOpen,
    setAuthModalOpen,
    updateCartItem,
    removeCartItem,
    refreshCart,
    notifyToast,
    setActivePage,
    setAccountTab,
    activeTableNumber,
  } = useApp();

  const [step, setStep] = useState('cart');
  const [couponInput, setCouponInput] = useState('');
  const [appliedCouponCode, setAppliedCouponCode] = useState(undefined);
  const [addresses, setAddresses] = useState([]);
  const [selectedAddressId, setSelectedAddressId] = useState('new');
  const [newAddress, setNewAddress] = useState({
    recipient_name: '',
    phone: '',
    street: '',
    city: 'Bengaluru',
    state: 'Karnataka',
    postal_code: '',
    instructions: '',
  });
  const [paymentMethod, setPaymentMethod] = useState('UPI');
  const [paymentChannelLabel, setPaymentChannelLabel] = useState('GPay / UPI');
  const [notes, setNotes] = useState('');
  const [placingOrder, setPlacingOrder] = useState(false);
  const [checkoutKey, setCheckoutKey] = useState(() => makeIdempotencyKey());

  // Immediate vs Scheduled Delivery
  const [deliveryMode, setDeliveryMode] = useState('immediate');
  const tomorrowIso = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
  const [scheduledDate, setScheduledDate] = useState(tomorrowIso);
  const [mealSlot, setMealSlot] = useState('Lunch');
  const [recurrence, setRecurrence] = useState('once');
  const [customDays, setCustomDays] = useState('Mon,Wed,Fri');
  const [slots, setSlots] = useState([]);
  const [createdScheduled, setCreatedScheduled] = useState(null);

  const [createdOrder, setCreatedOrder] = useState(null);
  const [qrSvg, setQrSvg] = useState(null);
  const [orderQrSvg, setOrderQrSvg] = useState(null);
  const [txnRef, setTxnRef] = useState('');
  const [utrInput, setUtrInput] = useState('');
  const [verifyingPayment, setVerifyingPayment] = useState(false);

  useEffect(() => {
    if (!cartDrawerOpen || !user) return;
    apiRequest('/api/accounts/addresses/')
      .then((list) => {
        setAddresses(list);
        const def = list.find((a) => a.is_default) || list[0];
        if (def) setSelectedAddressId(def.id);
        else setSelectedAddressId('new');
      })
      .catch(() => {});
  }, [cartDrawerOpen, user]);

  useEffect(() => {
    if (!cartDrawerOpen || deliveryMode !== 'scheduled') return;
    apiRequest(`/api/scheduling/slots/?date=${encodeURIComponent(scheduledDate)}`)
      .then(setSlots)
      .catch(() => {});
  }, [cartDrawerOpen, deliveryMode, scheduledDate]);

  useEffect(() => {
    if (!cartDrawerOpen) {
      if (step === 'confirmed') {
        setStep('cart');
        setCreatedScheduled(null);
      }
    }
  }, [cartDrawerOpen, step]);

  if (!cartDrawerOpen) return null;

  const handleApplyCoupon = async () => {
    if (!couponInput.trim()) return;
    try {
      await apiRequest('/api/coupons/apply/', {
        method: 'POST',
        body: JSON.stringify({ code: couponInput.trim() }),
      });
      setAppliedCouponCode(couponInput.trim().toUpperCase());
      await refreshCart(couponInput.trim().toUpperCase());
      notifyToast(`Coupon ${couponInput.trim().toUpperCase()} applied`, 'success');
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Invalid coupon', 'error');
    }
  };

  const handlePlaceOrder = async (e) => {
    e.preventDefault();
    if (!user) {
      setAuthModalOpen(true);
      return;
    }
    setPlacingOrder(true);
    try {
      if (deliveryMode === 'scheduled') {
        const schedPayload = {
          meal_slot: mealSlot,
          scheduled_date: scheduledDate,
          recurrence,
          custom_days: recurrence === 'custom' ? customDays : '',
          payment_method: paymentMethod,
        };
        if (selectedAddressId === 'new') schedPayload.address_override = newAddress;
        else schedPayload.address_id = selectedAddressId;

        const sched = await apiRequest('/api/scheduled-orders/', {
          method: 'POST',
          body: JSON.stringify(schedPayload),
        });
        setCreatedScheduled(sched);
        setCreatedOrder(null);
        await refreshCart();
        setStep('confirmed');
        notifyToast(`${mealSlot} scheduled for ${scheduledDate}!`, 'success');
        return;
      }

      const finalNotes = activeTableNumber
        ? `[Table #${activeTableNumber}] ${notes}`.trim()
        : notes;

      const payload = {
        coupon_code: appliedCouponCode,
        payment_method: paymentMethod,
        notes: finalNotes,
        idempotency_key: checkoutKey,
      };
      if (selectedAddressId === 'new') {
        payload.address_override = newAddress;
      } else {
        payload.address_id = selectedAddressId;
      }

      const res = await apiRequest('/api/orders/', {
        method: 'POST',
        body: JSON.stringify(payload),
      });

      setCreatedOrder(res.order);
      setCreatedScheduled(null);
      setQrSvg(res.qr_svg);
      setOrderQrSvg(res.order_qr_svg || null);
      setTxnRef(res.transaction_ref);
      setAppliedCouponCode(undefined);
      setCouponInput('');
      setCheckoutKey(makeIdempotencyKey());
      await refreshCart();

      if (paymentMethod === 'COD') {
        setStep('confirmed');
        notifyToast(`Order ${res.order.order_number} placed (Cash on Delivery)`, 'success');
      } else {
        setStep('payment_verify');
      }
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Unable to place order', 'error');
    } finally {
      setPlacingOrder(false);
    }
  };

  const handleVerifyOnlinePayment = async (e) => {
    e.preventDefault();
    if (!createdOrder) return;
    setVerifyingPayment(true);
    try {
      const updated = await apiRequest('/api/payments/verify/', {
        method: 'POST',
        body: JSON.stringify({
          order_id: createdOrder.id,
          transaction_ref: txnRef,
          provider_utr: utrInput,
        }),
      });
      setCreatedOrder(updated);
      setStep('confirmed');
      setUtrInput('');
      notifyToast('Payment verified & order confirmed!', 'success');
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Payment verification failed', 'error');
    } finally {
      setVerifyingPayment(false);
    }
  };

  const handleRazorpaySandboxCheckout = async () => {
    if (!createdOrder) return;
    setVerifyingPayment(true);
    try {
      const rzp = await apiRequest('/api/payments/razorpay/create-order/', {
        method: 'POST',
        body: JSON.stringify({ order_id: createdOrder.id }),
      });

      if (!rzp.sandbox_payment_preview) {
        notifyToast(`Gateway Order ${rzp.gateway_order_id} created — complete via UTR or gateway webhook.`, 'info');
        return;
      }

      await apiRequest('/api/payments/razorpay/verify/', {
        method: 'POST',
        body: JSON.stringify({
          order_id: createdOrder.id,
          gateway_order_id: rzp.gateway_order_id,
          gateway_payment_id: rzp.sandbox_payment_preview.gateway_payment_id,
          gateway_signature: rzp.sandbox_payment_preview.gateway_signature,
          channel_label: paymentChannelLabel,
        }),
      });

      const freshOrder = await apiRequest(`/api/orders/${createdOrder.id}/`);
      setCreatedOrder(freshOrder);
      setStep('confirmed');
      notifyToast('Razorpay HMAC payment verified & receipt generated!', 'success');
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Gateway verification failed', 'error');
    } finally {
      setVerifyingPayment(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-[#263238]/55 backdrop-blur-xs">
      <div className="flex h-full w-full max-w-lg flex-col bg-[#FFF8ED] shadow-2xl">
        {/* Drawer Header */}
        <div className="flex items-center justify-between border-b border-[#263238]/10 bg-white px-6 py-4">
          <div className="flex items-center gap-3">
            <svg width="28" height="28" viewBox="0 0 40 40" aria-hidden="true">
              <path
                d="M4 8 H10 L14 25 H31 L35 13 H12"
                fill="none"
                stroke="#2E8B57"
                strokeWidth="3"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <circle cx="16" cy="32" r="3" fill="#FF8C42" />
              <circle cx="29" cy="32" r="3" fill="#FF8C42" />
            </svg>
            <div>
              <h2 className="font-display text-lg font-bold text-[#263238]">
                {step === 'cart'
                  ? 'Your Food Basket'
                  : step === 'checkout'
                    ? 'Checkout & Scheduling'
                    : step === 'payment_verify'
                      ? 'Gateway & UPI Verification'
                      : createdScheduled
                        ? 'Meal Delivery Scheduled'
                        : 'Order Confirmed'}
              </h2>
              <p className="text-xs text-[#263238]/60">
                {cart.items.length} item(s) · GST {cart.gst_rate}% · Free delivery above ₹{cart.free_delivery_threshold}
              </p>
            </div>
          </div>

          <button
            type="button"
            aria-label="Close basket"
            onClick={() => setCartDrawerOpen(false)}
            className="flex h-9 w-9 items-center justify-center rounded-full border border-[#263238]/12 hover:bg-[#FFF8ED]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-6">
          {!user ? (
            <div className="flex flex-col items-center justify-center py-16 text-center">
              <p className="font-display text-xl font-bold text-[#263238]">Sign in to pack your basket</p>
              <p className="mt-2 max-w-xs text-sm text-[#263238]/70">
                Your basket, scheduled deliveries, and QR receipts sync securely with your SQLite account.
              </p>
              <button
                type="button"
                onClick={() => {
                  setCartDrawerOpen(false);
                  setAuthModalOpen(true);
                }}
                className="mt-5 rounded-xl bg-[#2E8B57] px-6 py-3 text-sm font-semibold text-white hover:bg-[#247246]"
              >
                Sign In / Create Account
              </button>
            </div>
          ) : step === 'cart' ? (
            cart.items.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-16 text-center">
                <p className="font-display text-xl font-bold text-[#263238]">Your basket is empty</p>
                <p className="mt-2 text-sm text-[#263238]/70">
                  Add aromatic biryanis, wood-fired pizzas, or fresh juices from our 160-dish kitchen.
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setCartDrawerOpen(false);
                    setActivePage('menu');
                  }}
                  className="mt-5 rounded-xl bg-[#2E8B57] px-6 py-3 text-sm font-semibold text-white"
                >
                  Browse Full Menu
                </button>
              </div>
            ) : (
              <div className="space-y-4">
                {cart.items.map((item) => (
                  <div
                    key={item.cart_item_id}
                    className="flex items-center gap-3.5 rounded-2xl border border-[#263238]/10 bg-white p-3"
                  >
                    <img
                      src={item.image_url}
                      alt={item.name}
                      referrerPolicy="no-referrer"
                      className="h-16 w-20 shrink-0 rounded-xl object-cover bg-[#FFF8ED]"
                    />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-semibold text-[#263238]">{item.name}</p>
                      <p className="text-xs text-[#263238]/60">
                        {item.is_veg ? 'Veg' : 'Non-Veg'} · ₹{item.price} each
                      </p>
                      <div className="mt-2 flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => updateCartItem(item.cart_item_id, item.quantity - 1)}
                          className="flex h-7 w-7 items-center justify-center rounded-lg border border-[#263238]/15 hover:bg-[#FFF8ED]"
                        >
                          <Minus className="h-3 w-3" />
                        </button>
                        <span className="w-6 text-center font-mono text-xs font-semibold">{item.quantity}</span>
                        <button
                          type="button"
                          onClick={() => updateCartItem(item.cart_item_id, item.quantity + 1)}
                          className="flex h-7 w-7 items-center justify-center rounded-lg border border-[#263238]/15 hover:bg-[#FFF8ED]"
                        >
                          <Plus className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                    <div className="text-right">
                      <p className="font-mono text-sm font-bold text-[#263238] tabular-nums">
                        ₹{item.line_total.toFixed(0)}
                      </p>
                      <button
                        type="button"
                        aria-label={`Remove ${item.name}`}
                        onClick={() => removeCartItem(item.cart_item_id)}
                        className="mt-2 text-[#263238]/45 hover:text-red-600"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                ))}

                {/* Coupon Box */}
                <div className="rounded-2xl border border-[#263238]/10 bg-white p-4">
                  <label className="flex items-center gap-1.5 text-xs font-semibold text-[#263238]">
                    <Tag className="h-3.5 w-3.5 text-[#FF8C42]" /> Apply Coupon Code
                  </label>
                  <div className="mt-2 flex gap-2">
                    <input
                      type="text"
                      value={couponInput}
                      onChange={(e) => setCouponInput(e.target.value)}
                      placeholder="Try FRESH20 or WELCOME50"
                      className="flex-1 rounded-xl border border-[#263238]/15 px-3 py-2 text-xs uppercase focus:border-[#2E8B57] focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={handleApplyCoupon}
                      className="rounded-xl bg-[#263238] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1b2429]"
                    >
                      Apply
                    </button>
                  </div>
                  {cart.applied_coupon && (
                    <p className="mt-2 text-xs font-medium text-[#2E8B57]">
                      Applied {cart.applied_coupon.code}: −₹{cart.discount_amount.toFixed(2)}
                    </p>
                  )}
                </div>

                {/* Server-Calculated Breakdown */}
                <div className="space-y-2 rounded-2xl border border-[#263238]/10 bg-white p-4 text-xs">
                  <div className="flex justify-between text-[#263238]/75">
                    <span>Subtotal</span>
                    <span className="font-mono tabular-nums">₹{cart.subtotal.toFixed(2)}</span>
                  </div>
                  {cart.discount_amount > 0 && (
                    <div className="flex justify-between text-[#2E8B57]">
                      <span>Coupon Discount</span>
                      <span className="font-mono tabular-nums">−₹{cart.discount_amount.toFixed(2)}</span>
                    </div>
                  )}
                  <div className="flex justify-between text-[#263238]/75">
                    <span>GST ({cart.gst_rate}%)</span>
                    <span className="font-mono tabular-nums">₹{cart.gst_amount.toFixed(2)}</span>
                  </div>
                  <div className="flex justify-between text-[#263238]/75">
                    <span>Delivery Fee</span>
                    <span className="font-mono tabular-nums">
                      {cart.delivery_fee === 0 ? 'FREE' : `₹${cart.delivery_fee.toFixed(2)}`}
                    </span>
                  </div>
                  <div className="flex justify-between border-t border-[#263238]/10 pt-2 text-sm font-bold text-[#263238]">
                    <span>Payable Total</span>
                    <span className="font-mono tabular-nums">₹{cart.total_amount.toFixed(2)}</span>
                  </div>
                </div>
              </div>
            )
          ) : step === 'checkout' ? (
            <form id="checkout-form" onSubmit={handlePlaceOrder} className="space-y-4">
              {/* Order Timing: Immediate vs Scheduled/Recurring */}
              <div className="rounded-2xl border border-[#263238]/10 bg-white p-4 space-y-3">
                <p className="flex items-center gap-1.5 text-sm font-bold text-[#263238]">
                  <CalendarClock className="h-4 w-4 text-[#2E8B57]" /> Delivery Timing
                </p>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => setDeliveryMode('immediate')}
                    className={`rounded-xl border p-2.5 font-semibold ${
                      deliveryMode === 'immediate'
                        ? 'border-[#2E8B57] bg-[#2E8B57]/10 text-[#2E8B57]'
                        : 'border-[#263238]/12 text-[#263238]'
                    }`}
                  >
                    Order Now (~25 mins)
                  </button>
                  <button
                    type="button"
                    onClick={() => setDeliveryMode('scheduled')}
                    className={`rounded-xl border p-2.5 font-semibold ${
                      deliveryMode === 'scheduled'
                        ? 'border-[#2E8B57] bg-[#2E8B57]/10 text-[#2E8B57]'
                        : 'border-[#263238]/12 text-[#263238]'
                    }`}
                  >
                    Schedule / Recurring
                  </button>
                </div>

                {deliveryMode === 'scheduled' && (
                  <div className="space-y-2.5 pt-1 text-xs">
                    <div className="grid grid-cols-2 gap-2">
                      <label className="font-semibold text-[#263238]">
                        Delivery Date
                        <input
                          type="date"
                          min={new Date().toISOString().slice(0, 10)}
                          value={scheduledDate}
                          onChange={(e) => setScheduledDate(e.target.value)}
                          className="mt-1 w-full rounded-xl border border-[#263238]/15 p-2"
                        />
                      </label>
                      <label className="font-semibold text-[#263238]">
                        Recurrence
                        <select
                          value={recurrence}
                          onChange={(e) => setRecurrence(e.target.value)}
                          className="mt-1 w-full rounded-xl border border-[#263238]/15 p-2"
                        >
                          <option value="once">One-Time Future</option>
                          <option value="daily">Daily Subscription</option>
                          <option value="weekly">Weekly Plan</option>
                          <option value="custom">Custom Days</option>
                        </select>
                      </label>
                    </div>
                    {recurrence === 'custom' && (
                      <input
                        placeholder="Custom days (e.g. Mon,Wed,Fri)"
                        value={customDays}
                        onChange={(e) => setCustomDays(e.target.value)}
                        className="w-full rounded-xl border border-[#263238]/15 p-2"
                      />
                    )}
                    <div className="grid grid-cols-2 gap-2">
                      {['Breakfast', 'Lunch', 'Evening Snacks', 'Dinner'].map((slotName) => {
                        const meta = slots.find((s) => s.meal_slot === slotName);
                        const full = meta ? !meta.available : false;
                        return (
                          <button
                            key={slotName}
                            type="button"
                            disabled={full}
                            onClick={() => setMealSlot(slotName)}
                            className={`rounded-xl border p-2 text-left transition-colors ${
                              full
                                ? 'border-red-200 bg-red-50/50 text-[#263238]/40 cursor-not-allowed'
                                : mealSlot === slotName
                                  ? 'border-[#2E8B57] bg-[#2E8B57]/10 text-[#2E8B57]'
                                  : 'border-[#263238]/12'
                            }`}
                          >
                            <p className="font-bold">{slotName}</p>
                            <p className="text-[10px] text-[#263238]/65">
                              {meta ? `${meta.time_window} · ${meta.remaining} left` : 'Open slot'}
                            </p>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>

              {/* Address Selection */}
              <div className="rounded-2xl border border-[#263238]/10 bg-white p-4">
                <p className="flex items-center gap-1.5 text-sm font-bold text-[#263238]">
                  <MapPin className="h-4 w-4 text-[#2E8B57]" /> Delivery Address
                </p>

                <div className="mt-3 space-y-2">
                  {addresses.map((addr) => (
                    <label
                      key={addr.id}
                      className={`block cursor-pointer rounded-xl border p-3 text-xs transition-colors ${
                        selectedAddressId === addr.id
                          ? 'border-[#2E8B57] bg-[#2E8B57]/5'
                          : 'border-[#263238]/12'
                      }`}
                    >
                      <input
                        type="radio"
                        name="address"
                        checked={selectedAddressId === addr.id}
                        onChange={() => setSelectedAddressId(addr.id)}
                        className="mr-2 accent-[#2E8B57]"
                      />
                      <span className="font-semibold">{addr.recipient_name}</span> · {addr.phone}
                      <p className="mt-1 pl-5 text-[#263238]/70">
                        {addr.street}, {addr.city}, {addr.state} - {addr.postal_code}
                      </p>
                    </label>
                  ))}

                  <label
                    className={`block cursor-pointer rounded-xl border p-3 text-xs ${
                      selectedAddressId === 'new' ? 'border-[#2E8B57] bg-[#2E8B57]/5' : 'border-[#263238]/12'
                    }`}
                  >
                    <input
                      type="radio"
                      name="address"
                      checked={selectedAddressId === 'new'}
                      onChange={() => setSelectedAddressId('new')}
                      className="mr-2 accent-[#2E8B57]"
                    />
                    <span className="font-semibold">Use a different delivery address</span>
                  </label>
                </div>

                {selectedAddressId === 'new' && (
                  <div className="mt-3 grid grid-cols-2 gap-2.5 text-xs">
                    <input
                      required
                      placeholder="Recipient Name"
                      value={newAddress.recipient_name}
                      onChange={(e) => setNewAddress({ ...newAddress, recipient_name: e.target.value })}
                      className="rounded-xl border border-[#263238]/15 p-2.5"
                    />
                    <input
                      required
                      placeholder="Phone Number"
                      value={newAddress.phone}
                      onChange={(e) => setNewAddress({ ...newAddress, phone: e.target.value })}
                      className="rounded-xl border border-[#263238]/15 p-2.5"
                    />
                    <input
                      required
                      placeholder="Street / Flat / Landmark"
                      value={newAddress.street}
                      onChange={(e) => setNewAddress({ ...newAddress, street: e.target.value })}
                      className="col-span-2 rounded-xl border border-[#263238]/15 p-2.5"
                    />
                    <input
                      required
                      placeholder="City"
                      value={newAddress.city}
                      onChange={(e) => setNewAddress({ ...newAddress, city: e.target.value })}
                      className="rounded-xl border border-[#263238]/15 p-2.5"
                    />
                    <input
                      required
                      placeholder="Postal Code"
                      value={newAddress.postal_code}
                      onChange={(e) => setNewAddress({ ...newAddress, postal_code: e.target.value })}
                      className="rounded-xl border border-[#263238]/15 p-2.5"
                    />
                    <input
                      placeholder="Delivery instructions (optional)"
                      value={newAddress.instructions}
                      onChange={(e) => setNewAddress({ ...newAddress, instructions: e.target.value })}
                      className="col-span-2 rounded-xl border border-[#263238]/15 p-2.5"
                    />
                  </div>
                )}
              </div>

              {/* Payment Method Selector */}
              <div className="rounded-2xl border border-[#263238]/10 bg-white p-4">
                <p className="flex items-center gap-1.5 text-sm font-bold text-[#263238]">
                  <CreditCard className="h-4 w-4 text-[#FF8C42]" /> Payment Method
                </p>
                <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
                  {[
                    { id: 'UPI', label: 'UPI / GPay', channel: 'GPay / UPI' },
                    { id: 'UPI', label: 'PhonePe / Paytm', channel: 'PhonePe / Paytm' },
                    { id: 'QR', label: 'Scan UPI QR Code', channel: 'UPI QR' },
                    { id: 'CARD', label: 'Debit / Credit Card', channel: 'Razorpay Card' },
                    { id: 'NETBANKING', label: 'Net Banking', channel: 'NetBanking' },
                    { id: 'COD', label: 'Cash on Delivery', channel: 'COD' },
                  ].map((m) => (
                    <button
                      key={m.label}
                      type="button"
                      onClick={() => {
                        setPaymentMethod(m.id);
                        setPaymentChannelLabel(m.channel);
                      }}
                      className={`rounded-xl border p-2.5 text-left font-semibold transition-colors ${
                        paymentChannelLabel === m.channel
                          ? 'border-[#2E8B57] bg-[#2E8B57]/10 text-[#2E8B57]'
                          : 'border-[#263238]/12 text-[#263238]'
                      }`}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
                <p className="mt-2.5 text-[11px] text-[#263238]/65">
                  Protected with checkout idempotency keys &amp; HMAC-SHA256 gateway verification.
                </p>
              </div>

              <div className="rounded-2xl border border-[#263238]/10 bg-white p-4">
                <label className="text-xs font-semibold text-[#263238]">Kitchen / Spice Notes</label>
                <textarea
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="E.g. Extra raita, less spicy..."
                  className="mt-1.5 w-full rounded-xl border border-[#263238]/15 p-2.5 text-xs"
                />
              </div>
            </form>
          ) : step === 'payment_verify' && createdOrder ? (
            <div className="space-y-4">
              <div className="rounded-2xl border border-[#263238]/10 bg-white p-5 text-center">
                <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#2E8B57]">
                  <QrCode className="h-4 w-4" /> Order {createdOrder.order_number} · PENDING PAYMENT
                </div>
                <p className="mt-2 font-mono text-2xl font-bold text-[#263238] tabular-nums">
                  ₹{createdOrder.total_amount.toFixed(2)}
                </p>
                {qrSvg && (
                  <img
                    src={svgToDataUrl(qrSvg)}
                    alt="UPI Payment QR"
                    className="mx-auto my-4 h-44 w-44 rounded-2xl border border-[#263238]/10 bg-white p-2 shadow-sm"
                  />
                )}
                <p className="text-xs text-[#263238]/70">
                  Reference: <span className="font-mono font-semibold">{txnRef}</span>
                </p>
              </div>

              {/* Instant Razorpay Sandbox/Live Verification */}
              <div className="rounded-2xl border border-[#2E8B57]/30 bg-white p-4 space-y-2.5">
                <p className="text-xs font-bold text-[#263238]">
                  Option 1: Instant Gateway Checkout ({paymentChannelLabel})
                </p>
                <button
                  type="button"
                  disabled={verifyingPayment}
                  onClick={handleRazorpaySandboxCheckout}
                  className="w-full rounded-xl bg-[#2E8B57] py-3 text-sm font-semibold text-white hover:bg-[#247246]"
                >
                  {verifyingPayment ? 'Processing Gateway...' : `Pay & Verify via ${paymentChannelLabel} (Razorpay)`}
                </button>
              </div>

              <form onSubmit={handleVerifyOnlinePayment} className="rounded-2xl border border-[#263238]/10 bg-white p-4 space-y-3">
                <div className="flex items-start gap-2 text-xs text-[#263238]/80">
                  <ShieldCheck className="h-4 w-4 shrink-0 text-[#2E8B57] mt-0.5" />
                  <span>
                    Option 2: Or enter your 6+ character UTR / Bank Transaction ID from your UPI app.
                  </span>
                </div>
                <input
                  required
                  minLength={6}
                  value={utrInput}
                  onChange={(e) => setUtrInput(e.target.value)}
                  placeholder="Enter UTR / Transaction ID (e.g. UTR40928172)"
                  className="w-full rounded-xl border border-[#263238]/15 p-3 font-mono text-xs focus:border-[#2E8B57] focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={verifyingPayment}
                  className="w-full rounded-xl bg-[#263238] py-2.5 text-xs font-semibold text-white"
                >
                  {verifyingPayment ? 'Verifying...' : 'Verify UTR Reference'}
                </button>
              </form>
            </div>
          ) : createdScheduled ? (
            <div className="space-y-4 text-center">
              <div className="rounded-2xl border border-[#263238]/10 bg-white p-6 space-y-2">
                <CheckCircle2 className="mx-auto h-12 w-12 text-[#2E8B57]" />
                <h3 className="font-display text-xl font-bold text-[#263238]">
                  {createdScheduled.meal_slot} Scheduled!
                </h3>
                <p className="text-xs text-[#263238]/75">
                  Date: <strong>{createdScheduled.scheduled_date}</strong> ({createdScheduled.time_window}) · Recurrence:{' '}
                  <strong className="uppercase">{createdScheduled.recurrence}</strong>
                </p>
                <p className="font-mono text-xl font-bold text-[#263238]">
                  ₹{Number(createdScheduled.total_amount).toFixed(2)}
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setCartDrawerOpen(false);
                    setAccountTab('scheduled');
                    setActivePage('account');
                  }}
                  className="mt-4 w-full rounded-xl bg-[#2E8B57] py-2.5 text-xs font-semibold text-white"
                >
                  Manage Scheduled Orders
                </button>
              </div>
            </div>
          ) : createdOrder ? (
            <div className="space-y-4 text-center">
              <div className="rounded-2xl border border-[#263238]/10 bg-white p-6">
                <CheckCircle2 className="mx-auto h-12 w-12 text-[#2E8B57]" />
                <h3 className="mt-3 font-display text-xl font-bold text-[#263238]">
                  Order {createdOrder.order_number} Placed!
                </h3>
                <p className="mt-1 text-xs text-[#263238]/70">
                  Status: <span className="font-semibold">{createdOrder.order_status}</span> · Payment:{' '}
                  <span className="font-semibold">{createdOrder.payment_status}</span>
                </p>
                <p className="mt-3 font-mono text-xl font-bold text-[#263238]">
                  ₹{createdOrder.total_amount.toFixed(2)}
                </p>

                {orderQrSvg && (
                  <div className="mt-4 rounded-xl bg-[#FFF8ED] p-3">
                    <p className="text-[11px] font-semibold text-[#263238]">Unique Order Verification QR</p>
                    <img
                      src={svgToDataUrl(orderQrSvg)}
                      alt={`Order ${createdOrder.order_number} QR`}
                      className="mx-auto my-2 h-32 w-32 rounded-lg bg-white p-1"
                    />
                    <button
                      type="button"
                      onClick={() => downloadSvgAsFile(orderQrSvg, `${createdOrder.order_number}-QR.svg`)}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#2E8B57] hover:underline"
                    >
                      <Download className="h-3.5 w-3.5" /> Download Order QR (SVG)
                    </button>
                  </div>
                )}

                <div className="mt-5 flex flex-col gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      downloadAuthorizedFile(
                        `/api/invoices/${createdOrder.id}/pdf/`,
                        `INV-${createdOrder.order_number}.pdf`,
                      )
                    }
                    className="inline-flex items-center justify-center gap-2 rounded-xl border border-[#263238]/15 py-2.5 text-xs font-semibold text-[#263238] hover:bg-[#FFF8ED]"
                  >
                    <FileDown className="h-4 w-4 text-[#2E8B57]" /> Download Tax Invoice (PDF)
                  </button>
                  {createdOrder.payment?.id && (
                    <button
                      type="button"
                      onClick={() =>
                        downloadAuthorizedFile(
                          `/api/payments/${createdOrder.payment.id}/receipt/`,
                          `RCPT-${createdOrder.order_number}.pdf`,
                        )
                      }
                      className="inline-flex items-center justify-center gap-2 rounded-xl border border-[#263238]/15 py-2.5 text-xs font-semibold text-[#263238] hover:bg-[#FFF8ED]"
                    >
                      <FileDown className="h-4 w-4 text-[#FF8C42]" /> Download Payment Receipt (PDF)
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setCartDrawerOpen(false);
                      setAccountTab('orders');
                      setActivePage('account');
                    }}
                    className="rounded-xl bg-[#2E8B57] py-2.5 text-xs font-semibold text-white"
                  >
                    Track Order Live
                  </button>
                </div>
              </div>
            </div>
          ) : null}
        </div>

        {/* Drawer Footer */}
        {user && cart.items.length > 0 && step === 'cart' && (
          <div className="border-t border-[#263238]/10 bg-white p-5">
            <button
              type="button"
              onClick={() => setStep('checkout')}
              className="w-full rounded-xl bg-[#2E8B57] py-3.5 text-sm font-semibold text-white hover:bg-[#247246]"
            >
              Proceed to Checkout · ₹{cart.total_amount.toFixed(2)}
            </button>
          </div>
        )}

        {user && step === 'checkout' && (
          <div className="flex gap-3 border-t border-[#263238]/10 bg-white p-5">
            <button
              type="button"
              onClick={() => setStep('cart')}
              className="rounded-xl border border-[#263238]/15 px-4 py-3 text-xs font-semibold text-[#263238]"
            >
              Back
            </button>
            <button
              type="submit"
              form="checkout-form"
              disabled={placingOrder}
              className="flex-1 rounded-xl bg-[#2E8B57] py-3 text-sm font-semibold text-white hover:bg-[#247246] disabled:opacity-50"
            >
              {placingOrder
                ? 'Processing...'
                : deliveryMode === 'scheduled'
                  ? `Schedule ${mealSlot} · ₹${cart.total_amount.toFixed(2)}`
                  : `Confirm Order · ₹${cart.total_amount.toFixed(2)}`}
            </button>
          </div>
        )}
      </div>
    </div>
  );
};
