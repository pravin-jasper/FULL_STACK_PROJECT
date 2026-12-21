/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React from 'react';
import { AppProvider, useApp } from './context/AppContext';
import { Navbar } from './components/Navbar';
import { StorefrontView } from './components/StorefrontView';
import { CustomerAccountView } from './components/CustomerAccountView';
import { AdminDashboard } from './components/AdminDashboard';
import { DeliveryDashboard } from './components/DeliveryDashboard';
import { ProductDetailModal } from './components/ProductDetailModal';
import { CartCheckoutDrawer } from './components/CartCheckoutDrawer';
import { AuthModal } from './components/AuthModal';
import { FoodChatbotWidget } from './components/FoodChatbotWidget';

const AppShell = () => {
  const { activePage, toasts } = useApp();

  const scrollToSection = (id) => {
    const el = document.getElementById(id);
    if (el) el.scrollIntoView({ behavior: 'smooth' });
  };

  return (
    <div className="min-h-screen bg-[#FFF8ED] text-[#263238]">
      <Navbar onNavigateSection={scrollToSection} />

      <main>
        {activePage === 'admin' ? (
          <AdminDashboard />
        ) : activePage === 'delivery' ? (
          <DeliveryDashboard />
        ) : activePage === 'account' ? (
          <CustomerAccountView />
        ) : activePage === 'menu' ? (
          <StorefrontView mode="menu" />
        ) : (
          <StorefrontView mode="home" />
        )}
      </main>

      <ProductDetailModal />
      <CartCheckoutDrawer />
      <AuthModal />
      <FoodChatbotWidget />

      {/* Toast Stack */}
      <div className="pointer-events-none fixed bottom-5 left-5 z-50 flex flex-col gap-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`rounded-xl px-4 py-2.5 text-xs font-semibold text-white shadow-lg ${
              t.tone === 'error'
                ? 'bg-[#C93B2B]'
                : t.tone === 'info'
                  ? 'bg-[#263238]'
                  : 'bg-[#2E8B57]'
            }`}
          >
            {t.text}
          </div>
        ))}
      </div>
    </div>
  );
};

export default function App() {
  return (
    <AppProvider>
      <AppShell />
    </AppProvider>
  );
}
