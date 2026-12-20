import React, { useState } from 'react';
import { Bell, LogOut, Menu, ShoppingBag, User as UserIcon, X } from 'lucide-react';
import { useApp } from '../context/AppContext';

export const Navbar = ({ onNavigateSection }) => {
  const {
    user,
    settings,
    cart,
    notifications,
    activePage,
    setActivePage,
    setAuthModalOpen,
    setCartDrawerOpen,
    markNotificationsRead,
    logout,
  } = useApp();

  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);

  const cartCount = cart.items.reduce((sum, it) => sum + it.quantity, 0);
  const unreadCount = notifications.filter((n) => !n.is_read).length;
  const shopName = settings?.shop_name || 'HarvestBasket';

  const handleLinkClick = (target, section) => {
    setActivePage(target);
    setMobileMenuOpen(false);
    if (section) {
      setTimeout(() => onNavigateSection(section), 60);
    } else {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  };

  return (
    <header className="sticky top-0 z-40 border-b border-[#263238]/10 bg-[#FFF8ED]/95 backdrop-blur-md">
      <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-8 px-4 py-3.5 sm:px-8">
        {/* Zone 1: Single-line Brand Wordmark */}
        <button
          type="button"
          onClick={() => handleLinkClick('home')}
          className="font-display text-xl font-extrabold tracking-tight text-[#263238] whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-2 focus-visible:outline-[#2E8B57]"
        >
          {shopName}
        </button>

        {/* Zone 2: 4–5 concise single-line nav links */}
        <nav className="hidden md:flex items-center gap-7 text-sm font-medium text-[#263238]/75">
          {user?.role === 'admin' ? (
            <>
              <button
                type="button"
                onClick={() => handleLinkClick('admin')}
                className={`whitespace-nowrap shrink-0 transition-colors hover:text-[#2E8B57] ${
                  activePage === 'admin' ? 'text-[#2E8B57] font-semibold' : ''
                }`}
              >
                Admin Console
              </button>
              <button
                type="button"
                onClick={() => handleLinkClick('home')}
                className={`whitespace-nowrap shrink-0 transition-colors hover:text-[#2E8B57] ${
                  activePage === 'home' ? 'text-[#2E8B57] font-semibold' : ''
                }`}
              >
                Storefront
              </button>
              <button
                type="button"
                onClick={() => handleLinkClick('menu')}
                className={`whitespace-nowrap shrink-0 transition-colors hover:text-[#2E8B57] ${
                  activePage === 'menu' ? 'text-[#2E8B57] font-semibold' : ''
                }`}
              >
                Menu Catalog
              </button>
              <button
                type="button"
                onClick={() => handleLinkClick('account')}
                className={`whitespace-nowrap shrink-0 transition-colors hover:text-[#2E8B57] ${
                  activePage === 'account' ? 'text-[#2E8B57] font-semibold' : ''
                }`}
              >
                Profile
              </button>
            </>
          ) : user?.role === 'delivery' ? (
            <>
              <button
                type="button"
                onClick={() => handleLinkClick('delivery')}
                className={`whitespace-nowrap shrink-0 transition-colors hover:text-[#2E8B57] ${
                  activePage === 'delivery' ? 'text-[#2E8B57] font-semibold' : ''
                }`}
              >
                Rider Portal
              </button>
              <button
                type="button"
                onClick={() => handleLinkClick('home')}
                className={`whitespace-nowrap shrink-0 transition-colors hover:text-[#2E8B57] ${
                  activePage === 'home' ? 'text-[#2E8B57] font-semibold' : ''
                }`}
              >
                Storefront
              </button>
              <button
                type="button"
                onClick={() => handleLinkClick('menu')}
                className={`whitespace-nowrap shrink-0 transition-colors hover:text-[#2E8B57] ${
                  activePage === 'menu' ? 'text-[#2E8B57] font-semibold' : ''
                }`}
              >
                Menu
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                onClick={() => handleLinkClick('home')}
                className={`whitespace-nowrap shrink-0 transition-colors hover:text-[#2E8B57] ${
                  activePage === 'home' ? 'text-[#2E8B57] font-semibold' : ''
                }`}
              >
                Home
              </button>
              <button
                type="button"
                onClick={() => handleLinkClick('menu')}
                className={`whitespace-nowrap shrink-0 transition-colors hover:text-[#2E8B57] ${
                  activePage === 'menu' ? 'text-[#2E8B57] font-semibold' : ''
                }`}
              >
                Food Menu
              </button>
              <button
                type="button"
                onClick={() => handleLinkClick('home', 'categories-section')}
                className="whitespace-nowrap shrink-0 transition-colors hover:text-[#2E8B57]"
              >
                Categories
              </button>
              <button
                type="button"
                onClick={() => handleLinkClick('home', 'offers-section')}
                className="whitespace-nowrap shrink-0 transition-colors hover:text-[#2E8B57]"
              >
                Offers
              </button>
              <button
                type="button"
                onClick={() => (user ? handleLinkClick('account') : setAuthModalOpen(true))}
                className={`whitespace-nowrap shrink-0 transition-colors hover:text-[#2E8B57] ${
                  activePage === 'account' ? 'text-[#2E8B57] font-semibold' : ''
                }`}
              >
                {user ? 'My Orders' : 'Sign In'}
              </button>
            </>
          )}
        </nav>

        {/* Zone 3: Primary Action + Compact Account/Notifications */}
        <div className="flex items-center gap-3 shrink-0">
          {user && (
            <div className="relative">
              <button
                type="button"
                aria-label="Notifications"
                onClick={() => {
                  setNotifOpen((prev) => !prev);
                  if (!notifOpen && unreadCount > 0) {
                    markNotificationsRead();
                  }
                }}
                className="relative flex h-10 w-10 items-center justify-center rounded-xl border border-[#263238]/12 bg-white text-[#263238] transition-colors hover:border-[#2E8B57]"
              >
                <Bell className="h-4 w-4" />
                {unreadCount > 0 && (
                  <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-[#FF8C42] px-1 font-mono text-[10px] font-semibold text-white">
                    {unreadCount}
                  </span>
                )}
              </button>
              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 rounded-2xl border border-[#263238]/12 bg-white p-4 shadow-xl z-50">
                  <div className="mb-2 flex items-center justify-between border-b border-[#263238]/10 pb-2">
                    <span className="text-sm font-semibold text-[#263238]">Notifications</span>
                    <button
                      type="button"
                      onClick={() => setNotifOpen(false)}
                      className="text-xs text-[#263238]/60 hover:text-[#263238]"
                    >
                      Close
                    </button>
                  </div>
                  <div className="max-h-72 space-y-2 overflow-y-auto">
                    {notifications.length === 0 ? (
                      <p className="py-4 text-center text-xs text-[#263238]/60">No notifications yet.</p>
                    ) : (
                      notifications.slice(0, 8).map((n) => (
                        <div key={n.id} className="rounded-xl bg-[#FFF8ED] p-2.5 text-xs">
                          <p className="font-semibold text-[#263238]">{n.title}</p>
                          <p className="mt-0.5 text-[#263238]/75">{n.message}</p>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {user ? (
            <button
              type="button"
              onClick={() =>
                handleLinkClick(
                  user.role === 'admin' ? 'admin' : user.role === 'delivery' ? 'delivery' : 'account',
                )
              }
              className="hidden sm:flex items-center gap-2 rounded-xl border border-[#263238]/12 bg-white px-3 py-2 text-xs font-semibold text-[#263238] whitespace-nowrap shrink-0 transition-colors hover:border-[#2E8B57]"
            >
              <UserIcon className="h-3.5 w-3.5 text-[#2E8B57]" />
              <span className="max-w-[110px] truncate">{user.full_name}</span>
            </button>
          ) : null}

          <button
            type="button"
            onClick={() => setCartDrawerOpen(true)}
            className="flex items-center gap-2 rounded-xl bg-[#2E8B57] px-4 py-2.5 text-xs font-semibold text-white whitespace-nowrap shrink-0 transition-transform hover:-translate-y-0.5 hover:bg-[#257347] cursor-pointer"
          >
            <ShoppingBag className="h-4 w-4" />
            <span>Basket</span>
            <span className="font-mono tabular-nums">({cartCount})</span>
          </button>

          {user && (
            <button
              type="button"
              aria-label="Sign out"
              onClick={logout}
              className="hidden sm:flex h-10 w-10 items-center justify-center rounded-xl border border-[#263238]/12 bg-white text-[#263238]/75 hover:text-[#D9534F]"
              title="Sign Out"
            >
              <LogOut className="h-4 w-4" />
            </button>
          )}

          <button
            type="button"
            aria-label="Open menu"
            onClick={() => setMobileMenuOpen((v) => !v)}
            className="flex md:hidden h-10 w-10 items-center justify-center rounded-xl border border-[#263238]/12 bg-white text-[#263238]"
          >
            {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>
      </div>

      {/* Mobile Drawer */}
      {mobileMenuOpen && (
        <div className="border-t border-[#263238]/10 bg-[#FFF8ED] px-4 py-4 md:hidden">
          <div className="flex flex-col gap-3 text-sm font-medium">
            <button type="button" onClick={() => handleLinkClick('home')} className="text-left py-1.5">
              Home
            </button>
            <button type="button" onClick={() => handleLinkClick('menu')} className="text-left py-1.5">
              Food Menu (160 Dishes)
            </button>
            <button
              type="button"
              onClick={() => (user ? handleLinkClick('account') : setAuthModalOpen(true))}
              className="text-left py-1.5"
            >
              {user ? `Account (${user.full_name})` : 'Sign In / Register'}
            </button>
            {user?.role === 'admin' && (
              <button type="button" onClick={() => handleLinkClick('admin')} className="text-left py-1.5 text-[#2E8B57]">
                Admin Console
              </button>
            )}
            {user?.role === 'delivery' && (
              <button type="button" onClick={() => handleLinkClick('delivery')} className="text-left py-1.5 text-[#FF8C42]">
                Rider Portal
              </button>
            )}
            {user && (
              <button type="button" onClick={logout} className="text-left py-1.5 text-red-600">
                Sign Out
              </button>
            )}
          </div>
        </div>
      )}
    </header>
  );
};
