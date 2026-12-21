import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import {
  apiRequest,
  clearAuthSession,
  getStoredAccessToken,
  getStoredUser,
  saveAuthSession,
} from '../services/api';

const EMPTY_CART = {
  items: [],
  subtotal: 0,
  discount_amount: 0,
  applied_coupon: null,
  coupon_error: null,
  taxable_amount: 0,
  gst_rate: 5,
  gst_amount: 0,
  delivery_fee: 0,
  free_delivery_threshold: 499,
  total_amount: 0,
};

const AppContext = createContext(null);

export const AppProvider = ({ children }) => {
  const [user, setUser] = useState(() => getStoredUser());
  const [settings, setSettings] = useState(null);
  const [categories, setCategories] = useState([]);
  const [cart, setCart] = useState(EMPTY_CART);
  const [wishlistIds, setWishlistIds] = useState(new Set());
  const [notifications, setNotifications] = useState([]);
  const [activePage, setActivePage] = useState('home');
  const [accountTab, setAccountTab] = useState('orders');
  const [activeTableNumber, setActiveTableNumber] = useState(null);
  const [pendingReferralCode, setPendingReferralCode] = useState('');
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [cartDrawerOpen, setCartDrawerOpen] = useState(false);
  const [selectedProduct, setSelectedProduct] = useState(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [lastOrderUpdateTick, setLastOrderUpdateTick] = useState(0);
  const [toasts, setToasts] = useState([]);

  const notifyToast = useCallback((text, tone = 'success') => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToasts((prev) => [...prev.slice(-3), { id, text, tone }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3600);
  }, []);

  const refreshSettingsAndCategories = useCallback(async () => {
    try {
      const [s, cats] = await Promise.all([
        apiRequest('/api/settings/'),
        apiRequest('/api/categories/'),
      ]);
      setSettings(s);
      setCategories(cats);
    } catch (err) {
      console.error(err);
    }
  }, []);

  const refreshCart = useCallback(
    async (couponCode) => {
      if (!user) {
        setCart(EMPTY_CART);
        return;
      }
      try {
        const q = couponCode ? `?coupon=${encodeURIComponent(couponCode)}` : '';
        const data = await apiRequest(`/api/cart/${q}`);
        setCart(data);
      } catch {
        // ignore if logged out
      }
    },
    [user],
  );

  const refreshWishlist = useCallback(async () => {
    if (!user) {
      setWishlistIds(new Set());
      return;
    }
    try {
      const data = await apiRequest('/api/wishlist/');
      setWishlistIds(new Set(data.items.map((i) => i.id)));
    } catch {
      // ignore
    }
  }, [user]);

  const refreshNotifications = useCallback(async () => {
    if (!user) {
      setNotifications([]);
      return;
    }
    try {
      const data = await apiRequest('/api/notifications/');
      setNotifications(data);
    } catch {
      // ignore
    }
  }, [user]);

  useEffect(() => {
    refreshSettingsAndCategories();
    const params = new URLSearchParams(window.location.search);
    const refParam = params.get('ref');
    if (refParam && refParam.trim()) {
      const cleanRef = refParam.trim().toUpperCase();
      setPendingReferralCode(cleanRef);
      apiRequest('/api/referrals/track/', {
        method: 'POST',
        body: JSON.stringify({ referral_code: cleanRef }),
      }).catch(() => {});
    }
    const tableParam = params.get('table');
    if (tableParam && !Number.isNaN(Number(tableParam))) {
      const tbl = Number(tableParam);
      setActiveTableNumber(tbl);
      notifyToast(`Table #${tbl} QR active — browse & place table order!`, 'info');
    }
    if (params.get('menu') === 'qr') {
      setActivePage('menu');
    }
    const scanQrParam = params.get('scan_qr');
    if (scanQrParam) {
      apiRequest('/api/qr/scan/', {
        method: 'POST',
        body: JSON.stringify({ qr_token: scanQrParam }),
      })
        .then((res) => {
          if (res.verified && res.order) {
            notifyToast(`Verified Order ${res.order.order_number} (${res.order.order_status})`, 'success');
          }
        })
        .catch(() => {});
    }
  }, [refreshSettingsAndCategories, notifyToast]);

  useEffect(() => {
    refreshCart();
    refreshWishlist();
    refreshNotifications();
  }, [user, refreshCart, refreshWishlist, refreshNotifications]);

  // Live Django REST API synchronization for order tracking & notifications
  useEffect(() => {
    const token = getStoredAccessToken();
    if (!user || !token) {
      setWsConnected(false);
      return;
    }
    setWsConnected(true);
    const intervalId = setInterval(() => {
      refreshNotifications();
      setLastOrderUpdateTick((t) => t + 1);
    }, 12000);

    return () => {
      clearInterval(intervalId);
      setWsConnected(false);
    };
  }, [user, refreshNotifications]);

  const loginWithSession = useCallback(
    (access, refresh, nextUser) => {
      saveAuthSession(access, refresh, nextUser);
      setUser(nextUser);
      setAuthModalOpen(false);
      if (nextUser.role === 'admin') setActivePage('admin');
      else if (nextUser.role === 'delivery') setActivePage('delivery');
      else setActivePage('home');
      notifyToast(`Signed in as ${nextUser.full_name}`, 'success');
    },
    [notifyToast],
  );

  const switchSandboxRole = useCallback(
    async (role) => {
      const res = await apiRequest('/api/accounts/sandbox-session/', {
        method: 'POST',
        body: JSON.stringify({ role }),
      });
      loginWithSession(res.access, res.refresh, res.user);
    },
    [loginWithSession],
  );

  const logout = useCallback(() => {
    clearAuthSession();
    setUser(null);
    setCart(EMPTY_CART);
    setWishlistIds(new Set());
    setNotifications([]);
    setActivePage('home');
    notifyToast('Signed out securely', 'info');
  }, [notifyToast]);

  const addToCart = useCallback(
    async (productId, quantity = 1) => {
      if (!user) {
        setAuthModalOpen(true);
        notifyToast('Sign in to add items to your basket', 'info');
        return;
      }
      try {
        const updated = await apiRequest('/api/cart/add/', {
          method: 'POST',
          body: JSON.stringify({ product_id: productId, quantity }),
        });
        setCart(updated);
        notifyToast('Added to basket', 'success');
      } catch (err) {
        notifyToast(err instanceof Error ? err.message : 'Unable to add item', 'error');
      }
    },
    [user, notifyToast],
  );

  const updateCartItem = useCallback(
    async (cartItemId, quantity) => {
      try {
        const updated = await apiRequest(`/api/cart/items/${cartItemId}/`, {
          method: 'PUT',
          body: JSON.stringify({ quantity }),
        });
        setCart(updated);
      } catch (err) {
        notifyToast(err instanceof Error ? err.message : 'Update failed', 'error');
      }
    },
    [notifyToast],
  );

  const removeCartItem = useCallback(
    async (cartItemId) => {
      try {
        const updated = await apiRequest(`/api/cart/items/${cartItemId}/`, {
          method: 'DELETE',
        });
        setCart(updated);
      } catch (err) {
        notifyToast(err instanceof Error ? err.message : 'Remove failed', 'error');
      }
    },
    [notifyToast],
  );

  const toggleWishlist = useCallback(
    async (productId) => {
      if (!user) {
        setAuthModalOpen(true);
        notifyToast('Sign in to save dishes to your wishlist', 'info');
        return;
      }
      try {
        const res = await apiRequest('/api/wishlist/add/', {
          method: 'POST',
          body: JSON.stringify({ product_id: productId }),
        });
        setWishlistIds((prev) => {
          const next = new Set(prev);
          if (res.added) next.add(productId);
          else next.delete(productId);
          return next;
        });
        notifyToast(res.added ? 'Saved to wishlist' : 'Removed from wishlist', 'info');
      } catch (err) {
        notifyToast(err instanceof Error ? err.message : 'Wishlist update failed', 'error');
      }
    },
    [user, notifyToast],
  );

  const markNotificationsRead = useCallback(async () => {
    if (!user) return;
    await apiRequest('/api/notifications/mark-read/', { method: 'POST' });
    setNotifications((prev) => prev.map((n) => ({ ...n, is_read: 1 })));
  }, [user]);

  return (
    <AppContext.Provider
      value={{
        user,
        settings,
        categories,
        cart,
        wishlistIds,
        notifications,
        activePage,
        setActivePage,
        accountTab,
        setAccountTab,
        activeTableNumber,
        setActiveTableNumber,
        pendingReferralCode,
        authModalOpen,
        setAuthModalOpen,
        cartDrawerOpen,
        setCartDrawerOpen,
        selectedProduct,
        setSelectedProduct,
        wsConnected,
        lastOrderUpdateTick,
        toasts,
        notifyToast,
        loginWithSession,
        switchSandboxRole,
        logout,
        refreshCart,
        addToCart,
        updateCartItem,
        removeCartItem,
        toggleWishlist,
        refreshNotifications,
        markNotificationsRead,
        refreshSettingsAndCategories,
      }}
    >
      {children}
    </AppContext.Provider>
  );
};

export function useApp() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useApp must be used inside AppProvider');
  return ctx;
}
