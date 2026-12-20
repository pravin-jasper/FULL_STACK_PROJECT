import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, MapPin, Phone, Truck } from 'lucide-react';
import { useApp } from '../context/AppContext';
import { apiRequest } from '../services/api';

const DELIVERY_STATUSES = [
  'Assigned',
  'Accepted',
  'Preparing for Pickup',
  'Picked Up',
  'Out for Delivery',
  'Delivered',
  'Delivery Failed',
];

export const DeliveryDashboard = () => {
  const { user, notifyToast, lastOrderUpdateTick, wsConnected } = useApp();
  const [orders, setOrders] = useState([]);
  const [profile, setProfile] = useState(null);
  const [view, setView] = useState('active');

  const loadDelivery = useCallback(async () => {
    if (!user || user.role !== 'delivery') return;
    try {
      const [ords, prof] = await Promise.all([
        apiRequest('/api/delivery/orders/'),
        apiRequest('/api/delivery/profile/'),
      ]);
      setOrders(ords);
      setProfile(prof);
    } catch (err) {
      console.error(err);
    }
  }, [user]);

  useEffect(() => {
    loadDelivery();
  }, [loadDelivery, lastOrderUpdateTick]);

  if (!user || user.role !== 'delivery') {
    return (
      <div className="mx-auto max-w-xl px-4 py-20 text-center">
        <h2 className="font-display text-2xl font-bold text-[#263238]">Delivery Partner Portal</h2>
        <p className="mt-2 text-xs text-[#263238]/70">Sign in as a Delivery Staff member to view assigned deliveries.</p>
      </div>
    );
  }

  const activeOrders = orders.filter((o) => !['Delivered', 'Delivery Failed'].includes(o.delivery_status));
  const historyOrders = orders.filter((o) => ['Delivered', 'Delivery Failed'].includes(o.delivery_status));
  const list = view === 'active' ? activeOrders : historyOrders;

  const updateStatus = async (orderId, status) => {
    try {
      await apiRequest(`/api/delivery/orders/${orderId}/status/`, {
        method: 'POST',
        body: JSON.stringify({ status }),
      });
      notifyToast(`Status updated to ${status}`, 'success');
      loadDelivery();
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Status update failed', 'error');
    }
  };

  return (
    <div className="mx-auto max-w-[1440px] px-4 py-8 sm:px-8">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#263238]/10 pb-5">
        <div>
          <h1 className="font-display text-3xl font-bold text-[#263238]">Delivery Partner Portal</h1>
          <p className="mt-1 text-xs text-[#263238]/70">
            Rider: {user.full_name} · Vehicle: {profile?.vehicle_number || 'EV-Scooter'} · Zone: {profile?.zone || 'Central'} ·{' '}
            <span className={wsConnected ? 'font-semibold text-[#2E8B57]' : 'text-[#FF8C42]'}>
              {wsConnected ? 'Live Dispatch Connected' : 'Connecting...'}
            </span>
          </p>
        </div>

        <div className="flex items-center gap-3">
          {profile && (
            <button
              type="button"
              onClick={async () => {
                await apiRequest('/api/delivery/profile/', {
                  method: 'PUT',
                  body: JSON.stringify({ is_available: !profile.is_available }),
                });
                loadDelivery();
              }}
              className={`rounded-xl px-4 py-2 text-xs font-semibold text-white ${
                profile.is_available ? 'bg-[#2E8B57]' : 'bg-[#263238]'
              }`}
            >
              {profile.is_available ? 'Available for Dispatch' : 'Offline'}
            </button>
          )}

          <div className="flex rounded-xl border border-[#263238]/10 bg-white p-1">
            <button
              type="button"
              onClick={() => setView('active')}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                view === 'active' ? 'bg-[#FF8C42] text-white' : 'text-[#263238]/70'
              }`}
            >
              Assigned ({activeOrders.length})
            </button>
            <button
              type="button"
              onClick={() => setView('history')}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                view === 'history' ? 'bg-[#263238] text-white' : 'text-[#263238]/70'
              }`}
            >
              History ({historyOrders.length})
            </button>
          </div>
        </div>
      </div>

      <div className="mt-6 space-y-5">
        {list.length === 0 ? (
          <div className="rounded-2xl border border-[#263238]/10 bg-white p-12 text-center">
            <Truck className="mx-auto h-10 w-10 text-[#FF8C42]" />
            <p className="mt-2 font-display text-lg font-bold text-[#263238]">No deliveries in this queue</p>
          </div>
        ) : (
          list.map((ord) => (
            <div key={ord.id} className="rounded-2xl border border-[#263238]/10 bg-white p-5 shadow-xs">
              <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#263238]/10 pb-4">
                <div>
                  <p className="font-mono text-sm font-bold text-[#263238]">{ord.order_number}</p>
                  <p className="mt-0.5 text-xs text-[#263238]/70">
                    Current Delivery Status: <strong className="text-[#FF8C42]">{ord.delivery_status}</strong> ·{' '}
                    {ord.payment_method} ({ord.payment_status}) ·{' '}
                    <span className="font-mono font-semibold">₹{Number(ord.total_amount).toFixed(2)}</span>
                  </p>
                </div>

                {view === 'active' && (
                  <div className="flex flex-wrap gap-1.5">
                    {DELIVERY_STATUSES.map((st) => (
                      <button
                        key={st}
                        type="button"
                        onClick={() => updateStatus(ord.id, st)}
                        className={`rounded-lg px-2.5 py-1.5 text-[11px] font-semibold transition-colors ${
                          ord.delivery_status === st
                            ? 'bg-[#2E8B57] text-white'
                            : 'border border-[#263238]/12 bg-[#FFF8ED] text-[#263238] hover:border-[#2E8B57]'
                        }`}
                      >
                        {st}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2 text-xs">
                <div className="rounded-xl bg-[#FFF8ED] p-3.5 space-y-1.5">
                  <p className="font-bold text-[#263238] flex items-center gap-1.5">
                    <MapPin className="h-3.5 w-3.5 text-[#2E8B57]" /> Customer &amp; Address
                  </p>
                  <p className="font-semibold">{ord.address.recipient_name}</p>
                  <p className="flex items-center gap-1 text-[#263238]/80">
                    <Phone className="h-3 w-3" /> {ord.address.phone}
                  </p>
                  <p className="text-[#263238]/75">
                    {ord.address.street}, {ord.address.city}, {ord.address.state} - {ord.address.postal_code}
                  </p>
                  {ord.address.instructions && (
                    <p className="font-medium text-[#FF8C42]">Instructions: {ord.address.instructions}</p>
                  )}
                </div>

                <div className="rounded-xl bg-[#FFF8ED] p-3.5 space-y-1.5">
                  <p className="font-bold text-[#263238] flex items-center gap-1.5">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#2E8B57]" /> Items to Deliver
                  </p>
                  {ord.items.map((it) => (
                    <div key={it.id} className="flex justify-between">
                      <span>
                        {it.product_name} × {it.quantity}
                      </span>
                      <span className="font-mono">₹{it.line_total.toFixed(0)}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
};
