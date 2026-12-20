import React, { useCallback, useEffect, useState } from 'react';
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Download,
  QrCode,
  Search,
  Shield,
  SlidersHorizontal,
  Sparkles,
  Star,
  Truck,
  User,
  Utensils,
  X,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { apiRequest, downloadSvgAsFile, svgToDataUrl } from '../services/api';
import { DeliveryScooterStage, Hero3DStage } from './Floating3DScene';
import { ProductCard } from './ProductCard';
import { SocialShareBar } from './SocialShareBar';

export const StorefrontView = ({ mode }) => {
  const {
    user,
    settings,
    categories,
    activePage,
    setActivePage,
    setAuthModalOpen,
    switchSandboxRole,
    notifyToast,
    activeTableNumber,
    setActiveTableNumber,
  } = useApp();

  const [featured, setFeatured] = useState([]);
  const [dailySpecials, setDailySpecials] = useState([]);
  const [recommendations, setRecommendations] = useState([]);
  const [banners, setBanners] = useState([]);
  const [rotationIntervalSec, setRotationIntervalSec] = useState(8);
  const [bannerIdx, setBannerIdx] = useState(0);
  const [specialOffset, setSpecialOffset] = useState(0);
  const [coupons, setCoupons] = useState([]);
  const [testimonials, setTestimonials] = useState([]);

  // Menu & Table QR Modal
  const [qrModalOpen, setQrModalOpen] = useState(false);
  const [selectedTableQr, setSelectedTableQr] = useState(1);
  const [menuQrData, setMenuQrData] = useState(null);
  const [tableQrData, setTableQrData] = useState(null);

  // Full 160-Product Menu Filter & Pagination State
  const [products, setProducts] = useState([]);
  const [totalProducts, setTotalProducts] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('all');
  const [vegFilter, setVegFilter] = useState('all');
  const [maxPrice, setMaxPrice] = useState('');
  const [minRating, setMinRating] = useState('');
  const [availableOnly, setAvailableOnly] = useState(false);
  const [sort, setSort] = useState('popular');
  const [loadingMenu, setLoadingMenu] = useState(false);

  useEffect(() => {
    Promise.all([
      apiRequest('/api/storefront/dynamic/'),
      apiRequest('/api/coupons/'),
      apiRequest('/api/testimonials/'),
    ])
      .then(([dynRes, coupRes, testRes]) => {
        setRotationIntervalSec(dynRes.rotation_interval_sec || 8);
        setBanners(dynRes.banners || []);
        setFeatured(dynRes.featured_dishes || []);
        setDailySpecials(dynRes.daily_specials || []);
        setRecommendations(dynRes.recommendations || []);
        setCoupons(coupRes);
        setTestimonials(testRes);
      })
      .catch(() => {});
  }, [user]);

  // Dynamic Food Rotation Timer (banners + daily specials)
  useEffect(() => {
    const ms = Math.max(3, rotationIntervalSec) * 1000;
    const timer = setInterval(() => {
      setBannerIdx((prev) => (banners.length > 0 ? (prev + 1) % banners.length : 0));
      setSpecialOffset((prev) => prev + 1);
    }, ms);
    return () => clearInterval(timer);
  }, [rotationIntervalSec, banners.length]);

  useEffect(() => {
    if (!qrModalOpen) return;
    apiRequest('/api/qr/menu/')
      .then(setMenuQrData)
      .catch(() => {});
    apiRequest(`/api/qr/table/${selectedTableQr}/`)
      .then(setTableQrData)
      .catch(() => {});
  }, [qrModalOpen, selectedTableQr]);

  const fetchCatalog = useCallback(async () => {
    setLoadingMenu(true);
    try {
      const qs = new URLSearchParams({
        page: String(page),
        page_size: '24',
        sort,
      });
      if (search.trim()) qs.set('search', search.trim());
      if (selectedCategory !== 'all') qs.set('category', selectedCategory);
      if (vegFilter !== 'all') qs.set('veg', vegFilter);
      if (maxPrice) qs.set('max_price', maxPrice);
      if (minRating) qs.set('min_rating', minRating);
      if (availableOnly) qs.set('available_only', 'true');

      const data = await apiRequest(`/api/products/?${qs.toString()}`);

      setProducts(data.items);
      setTotalProducts(data.total);
      setTotalPages(data.total_pages);
    } catch (err) {
      console.error(err);
    } finally {
      setLoadingMenu(false);
    }
  }, [page, search, selectedCategory, vegFilter, maxPrice, minRating, availableOnly, sort]);

  useEffect(() => {
    fetchCatalog();
  }, [fetchCatalog]);

  const handleCategoryPick = (slug) => {
    setSelectedCategory(slug);
    setPage(1);
    setActivePage('menu');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const activeBanner = banners.length > 0 ? banners[bannerIdx % banners.length] : null;
  const rotatingDishesPool = dailySpecials.length > 0 ? dailySpecials : featured;
  const rotatedSpecials =
    rotatingDishesPool.length > 0
      ? Array.from({ length: Math.min(4, rotatingDishesPool.length) }, (_, i) => {
          return rotatingDishesPool[(specialOffset + i) % rotatingDishesPool.length];
        })
      : [];

  if (mode === 'menu' || activePage === 'menu') {
    return (
      <div className="mx-auto max-w-[1440px] px-4 py-8 sm:px-8">
        {activeTableNumber && (
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#2E8B57]/30 bg-[#2E8B57]/10 px-4 py-3 text-xs">
            <span className="inline-flex items-center gap-2 font-semibold text-[#2E8B57]">
              <Utensils className="h-4 w-4" /> Dine-In Table #{activeTableNumber} Ordering Active — Orders attach to your table automatically.
            </span>
            <button
              type="button"
              onClick={() => setActiveTableNumber(null)}
              className="rounded-lg bg-white px-2.5 py-1 font-semibold text-[#263238]"
            >
              Switch to Delivery
            </button>
          </div>
        )}

        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#263238]/10 pb-6">
          <div>
            <h1 className="font-display text-3xl font-bold tracking-tight text-[#263238]">
              Complete Kitchen &amp; Grocery Menu
            </h1>
            <p className="mt-1 text-sm text-[#263238]/70">
              Showing <span className="font-mono font-semibold text-[#263238]">{totalProducts}</span> in-stock dishes across 14 culinary categories. Out-of-stock dishes are automatically hidden.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => setQrModalOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2.5 text-xs font-semibold text-[#263238] hover:border-[#2E8B57]"
            >
              <QrCode className="h-4 w-4 text-[#2E8B57]" /> Menu &amp; Table QR
            </button>
            <div className="relative w-full sm:w-80">
              <Search className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-[#263238]/50" />
              <input
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search biryani, dosa, pizza, ingredients..."
                className="w-full rounded-xl border border-[#263238]/15 bg-white py-2.5 pl-10 pr-4 text-sm focus:border-[#2E8B57] focus:outline-none"
              />
            </div>
          </div>
        </div>

        {/* Filter Bar */}
        <div className="mt-5 flex flex-wrap items-center gap-3 rounded-2xl border border-[#263238]/10 bg-white p-4">
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#263238]">
            <SlidersHorizontal className="h-3.5 w-3.5 text-[#2E8B57]" /> Filters:
          </span>

          <select
            value={selectedCategory}
            onChange={(e) => {
              setSelectedCategory(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-[#263238]/15 bg-[#FFF8ED] px-3 py-2 text-xs font-medium"
          >
            <option value="all">All 14 Categories</option>
            {categories.map((c) => (
              <option key={c.id} value={c.slug}>
                {c.name} ({c.product_count})
              </option>
            ))}
          </select>

          <div className="flex rounded-xl bg-[#FFF8ED] p-1">
            {[
              { id: 'all', label: 'All' },
              { id: 'veg', label: 'Veg' },
              { id: 'non_veg', label: 'Non-Veg' },
            ].map((v) => (
              <button
                key={v.id}
                type="button"
                onClick={() => {
                  setVegFilter(v.id);
                  setPage(1);
                }}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap shrink-0 transition-colors ${
                  vegFilter === v.id ? 'bg-white text-[#263238] shadow-xs' : 'text-[#263238]/65'
                }`}
              >
                {v.label}
              </button>
            ))}
          </div>

          <select
            value={maxPrice}
            onChange={(e) => {
              setMaxPrice(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-[#263238]/15 bg-[#FFF8ED] px-3 py-2 text-xs font-medium"
          >
            <option value="">Any Price</option>
            <option value="150">Under ₹150</option>
            <option value="250">Under ₹250</option>
            <option value="350">Under ₹350</option>
          </select>

          <select
            value={minRating}
            onChange={(e) => {
              setMinRating(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-[#263238]/15 bg-[#FFF8ED] px-3 py-2 text-xs font-medium"
          >
            <option value="">Any Rating</option>
            <option value="4.7">4.7★ &amp; Above</option>
            <option value="4.8">4.8★ &amp; Above</option>
          </select>

          <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-[#263238]">
            <input
              type="checkbox"
              checked={availableOnly}
              onChange={(e) => {
                setAvailableOnly(e.target.checked);
                setPage(1);
              }}
              className="accent-[#2E8B57]"
            />
            In Stock Only
          </label>

          <select
            value={sort}
            onChange={(e) => {
              setSort(e.target.value);
              setPage(1);
            }}
            className="ml-auto rounded-xl border border-[#263238]/15 bg-[#FFF8ED] px-3 py-2 text-xs font-semibold"
          >
            <option value="popular">Sort: Popularity</option>
            <option value="price_asc">Price: Low to High</option>
            <option value="price_desc">Price: High to Low</option>
            <option value="rating">Highest Rated</option>
            <option value="newest">Newest Added</option>
          </select>
        </div>

        {/* Share Menu */}
        <div className="mt-4">
          <SocialShareBar targetType="menu" targetId="full-menu" title="Explore HarvestBasket's 160-Dish Fresh Kitchen Menu!" />
        </div>

        {/* Product Grid */}
        {loadingMenu ? (
          <div className="mt-8 grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
            {Array.from({ length: 8 }).map((_, idx) => (
              <div key={idx} className="h-80 animate-pulse rounded-2xl bg-white" />
            ))}
          </div>
        ) : products.length === 0 ? (
          <div className="mt-8 rounded-2xl border border-[#263238]/10 bg-white p-14 text-center">
            <p className="font-display text-xl font-bold text-[#263238]">No dishes matched your search</p>
            <p className="mt-2 text-xs text-[#263238]/65">
              Try clearing your filters or searching for Biryani, Dosa, Pizza, or Paneer.
            </p>
            <button
              type="button"
              onClick={() => {
                setSearch('');
                setSelectedCategory('all');
                setVegFilter('all');
                setMaxPrice('');
                setMinRating('');
                setAvailableOnly(false);
                setPage(1);
              }}
              className="mt-4 rounded-xl bg-[#2E8B57] px-5 py-2.5 text-xs font-semibold text-white"
            >
              Reset All Filters
            </button>
          </div>
        ) : (
          <>
            <div className="mt-8 grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
              {products.map((prod) => (
                <ProductCard key={prod.id} product={prod} />
              ))}
            </div>

            {/* Pagination */}
            <div className="mt-10 flex items-center justify-center gap-3">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => {
                  setPage((p) => p - 1);
                  window.scrollTo({ top: 0, behavior: 'smooth' });
                }}
                className="flex items-center gap-1 rounded-xl border border-[#263238]/15 bg-white px-4 py-2 text-xs font-semibold disabled:opacity-40"
              >
                <ChevronLeft className="h-4 w-4" /> Previous
              </button>
              <span className="font-mono text-xs font-semibold text-[#263238]">
                Page {page} of {totalPages} ({totalProducts} items)
              </span>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => {
                  setPage((p) => p + 1);
                  window.scrollTo({ top: 0, behavior: 'smooth' });
                }}
                className="flex items-center gap-1 rounded-xl border border-[#263238]/15 bg-white px-4 py-2 text-xs font-semibold disabled:opacity-40"
              >
                Next <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </>
        )}

        {qrModalOpen && (
          <MenuTableQrModal
            menuQrData={menuQrData}
            tableQrData={tableQrData}
            selectedTableQr={selectedTableQr}
            setSelectedTableQr={setSelectedTableQr}
            onActivateTable={(tbl) => {
              setActiveTableNumber(tbl);
              setQrModalOpen(false);
              notifyToast(`Switched to Dine-In Table #${tbl}`, 'success');
            }}
            onClose={() => setQrModalOpen(false)}
          />
        )}
      </div>
    );
  }

  // ---------------- HOMEPAGE VIEW ----------------
  return (
    <div className="space-y-16 pb-16">
      {/* Table Active Banner */}
      {activeTableNumber && (
        <div className="mx-auto max-w-[1440px] px-4 pt-4 sm:px-8">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#2E8B57]/30 bg-[#2E8B57]/10 px-4 py-3 text-xs">
            <span className="inline-flex items-center gap-2 font-semibold text-[#2E8B57]">
              <Utensils className="h-4 w-4" /> Dining at Table #{activeTableNumber} — Add dishes to your basket for direct table service.
            </span>
            <button
              type="button"
              onClick={() => setActiveTableNumber(null)}
              className="rounded-lg bg-white px-3 py-1 font-semibold text-[#263238]"
            >
              Exit Table Mode
            </button>
          </div>
        </div>
      )}

      {/* 1. HERO SECTION */}
      <section className="mx-auto max-w-[1440px] px-4 pt-6 sm:px-8 lg:pt-10">
        <div className="grid grid-cols-1 items-center gap-10 lg:grid-cols-12">
          <div className="lg:col-span-6 space-y-6">
            <p className="text-xs font-semibold tracking-wide text-[#2E8B57]">
              {settings?.tagline || 'Fresh 3D Kitchen & Artisan Groceries Delivered Fast'}
            </p>

            <h1 className="font-display text-[clamp(2.3rem,4.2vw,3.75rem)] font-extrabold leading-[1.08] tracking-tight text-[#263238] text-balance">
              Crafted fresh, floating from our kitchen straight to your table.
            </h1>

            <p className="max-w-xl text-base leading-relaxed text-[#263238]/75">
              Order immediately or schedule Breakfast, Lunch &amp; Dinner deliveries across 160 authentic dishes with live
              order QR codes, instant Razorpay &amp; UPI verification, and real-time rider tracking.
            </p>

            {/* Hero Search & Primary Glowing CTA */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setActivePage('menu');
              }}
              className="flex flex-col gap-3 sm:flex-row"
            >
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-4 top-3.5 h-4 w-4 text-[#263238]/45" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search Chicken Biryani, Masala Dosa, Pizza..."
                  className="w-full rounded-xl border border-[#263238]/15 bg-white py-3 pl-11 pr-4 text-sm shadow-xs focus:border-[#2E8B57] focus:outline-none"
                />
              </div>
              <button
                type="submit"
                className="animate-cta-glow inline-flex items-center justify-center gap-2 rounded-xl bg-[#2E8B57] px-6 py-3 text-sm font-semibold text-white whitespace-nowrap shrink-0 hover:bg-[#247246] cursor-pointer"
              >
                <span>Explore 160 Dishes</span>
                <ArrowRight className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => setQrModalOpen(true)}
                className="inline-flex items-center justify-center gap-2 rounded-xl border border-[#263238]/15 bg-white px-4 py-3 text-xs font-semibold text-[#263238] hover:border-[#2E8B57]"
              >
                <QrCode className="h-4 w-4 text-[#2E8B57]" /> Menu QR
              </button>
            </form>

            {/* Clean Portal Access Links */}
            {!user && (
              <div className="flex flex-wrap items-center gap-3 pt-1 text-xs text-[#263238]/75">
                <span className="font-medium">Quick Portal Demo:</span>
                <button
                  type="button"
                  onClick={() => switchSandboxRole('customer')}
                  className="inline-flex items-center gap-1 font-semibold text-[#2E8B57] hover:underline"
                >
                  <User className="h-3.5 w-3.5" /> Customer
                </button>
                <span>·</span>
                <button
                  type="button"
                  onClick={() => switchSandboxRole('admin')}
                  className="inline-flex items-center gap-1 font-semibold text-[#263238] hover:underline"
                >
                  <Shield className="h-3.5 w-3.5" /> Admin Console
                </button>
                <span>·</span>
                <button
                  type="button"
                  onClick={() => switchSandboxRole('delivery')}
                  className="inline-flex items-center gap-1 font-semibold text-[#FF8C42] hover:underline"
                >
                  <Truck className="h-3.5 w-3.5" /> Delivery Rider
                </button>
                <span>·</span>
                <button
                  type="button"
                  onClick={() => setAuthModalOpen(true)}
                  className="font-semibold underline"
                >
                  Sign In / Register
                </button>
              </div>
            )}
          </div>

          <div className="lg:col-span-6">
            <Hero3DStage />
          </div>
        </div>
      </section>

      {/* 1B. DYNAMIC ROTATING PROMOTIONAL BANNER */}
      {activeBanner && (
        <section className="mx-auto max-w-[1440px] px-4 sm:px-8">
          <div className="relative overflow-hidden rounded-3xl border border-[#263238]/10 bg-[#263238] text-white shadow-lg">
            <div className="grid grid-cols-1 items-center md:grid-cols-12">
              <div className="p-6 sm:p-8 md:col-span-7 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#FFD166]">
                    <Sparkles className="h-3.5 w-3.5" /> {activeBanner.badge_text}
                  </span>
                  <span className="font-mono text-[11px] text-white/60">
                    Rotates every {rotationIntervalSec}s · {bannerIdx + 1}/{banners.length}
                  </span>
                </div>
                <h2 className="font-display text-2xl font-bold sm:text-3xl">{activeBanner.title}</h2>
                <p className="text-sm text-white/80">{activeBanner.subtitle}</p>
                <div className="flex flex-wrap items-center gap-3 pt-2">
                  <button
                    type="button"
                    onClick={() => handleCategoryPick(activeBanner.target_category_slug || 'all')}
                    className="rounded-xl bg-[#FF8C42] px-5 py-2.5 text-xs font-semibold text-white hover:bg-[#e57630]"
                  >
                    {activeBanner.cta_label || 'Order Now'}
                  </button>
                  <div className="flex gap-1.5">
                    {banners.map((b, i) => (
                      <button
                        key={b.id}
                        type="button"
                        aria-label={`Show banner ${i + 1}`}
                        onClick={() => setBannerIdx(i)}
                        className={`h-2 rounded-full transition-all ${
                          i === bannerIdx ? 'w-6 bg-[#FFD166]' : 'w-2 bg-white/30'
                        }`}
                      />
                    ))}
                  </div>
                </div>
              </div>
              <div className="h-52 md:h-64 md:col-span-5">
                <img
                  src={activeBanner.image_url}
                  alt={activeBanner.title}
                  referrerPolicy="no-referrer"
                  className="h-full w-full object-cover"
                />
              </div>
            </div>
          </div>
        </section>
      )}

      {/* 2. SHOP BY CATEGORIES (All 14 SQLite Categories) */}
      <section id="categories-section" className="mx-auto max-w-[1440px] px-4 sm:px-8">
        <div className="flex items-end justify-between gap-4">
          <div>
            <h2 className="font-display text-2xl font-bold text-[#263238] sm:text-3xl">Shop by Categories</h2>
            <p className="mt-1 text-sm text-[#263238]/70">
              Fourteen freshly curated culinary categories powered directly by SQLite.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setActivePage('menu')}
            className="text-xs font-semibold text-[#2E8B57] hover:underline whitespace-nowrap shrink-0"
          >
            View All 160 Dishes →
          </button>
        </div>

        <div className="mt-6 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {[
            {
              title: 'Biryani & Indian Heritage',
              slug: 'biryani',
              img: '/src/assets/images/photo_biryani_handi_1797061832948.jpg',
              sub: 'Dum handis, dosas & curries',
            },
            {
              title: 'Wood-Fired Pizza & Burgers',
              slug: 'pizza',
              img: '/src/assets/images/photo_woodfired_pizza_1797061832331.jpg',
              sub: 'Sourdough pies & brioche stacks',
            },
            {
              title: 'Chinese Wok & Fried Rice',
              slug: 'chinese-food',
              img: '/src/assets/images/cat_chinese_wok_1797061010014.jpg',
              sub: 'Hakka noodles & Manchurian',
            },
            {
              title: 'Desserts & Fresh Beverages',
              slug: 'desserts',
              img: '/src/assets/images/cat_desserts_drinks_1797061011917.jpg',
              sub: 'Gelato, cakes, juices & coffee',
            },
          ].map((spotlight) => (
            <button
              key={spotlight.slug}
              type="button"
              onClick={() => handleCategoryPick(spotlight.slug)}
              className="card-3d-hover group relative overflow-hidden rounded-2xl text-left shadow-sm"
            >
              <img
                src={spotlight.img}
                alt={spotlight.title}
                referrerPolicy="no-referrer"
                className="h-52 w-full object-cover transition-transform duration-300 group-hover:scale-105"
              />
              <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/30 to-transparent" />
              <div className="absolute bottom-4 left-4 right-4 text-white">
                <p className="font-display text-base font-bold">{spotlight.title}</p>
                <p className="text-xs text-white/80">{spotlight.sub}</p>
              </div>
            </button>
          ))}
        </div>

        <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
          {categories.map((cat) => (
            <button
              key={cat.id}
              type="button"
              onClick={() => handleCategoryPick(cat.slug)}
              className="flex flex-col items-start rounded-xl border border-[#263238]/10 bg-white px-3.5 py-3 text-left transition-colors hover:border-[#2E8B57] hover:bg-[#2E8B57]/5"
            >
              <span className="text-xs font-bold text-[#263238]">{cat.name}</span>
              <span className="mt-0.5 font-mono text-[11px] text-[#263238]/60">{cat.product_count} dishes</span>
            </button>
          ))}
        </div>
      </section>

      {/* 3. AUTO-ROTATING DAILY SPECIALS & PERSONALIZED RECOMMENDATIONS */}
      <section className="mx-auto max-w-[1440px] px-4 sm:px-8 space-y-10">
        {rotatedSpecials.length > 0 && (
          <div>
            <div className="flex items-end justify-between gap-4">
              <div>
                <h2 className="font-display text-2xl font-bold text-[#263238] sm:text-3xl">
                  Rotating Daily Specials
                </h2>
                <p className="mt-1 text-sm text-[#263238]/70">
                  Auto-rotating every {rotationIntervalSec}s with live stock checks (out-of-stock dishes hidden automatically).
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSpecialOffset((o) => o + 1)}
                className="rounded-xl border border-[#263238]/15 bg-white px-3.5 py-2 text-xs font-semibold text-[#263238] hover:border-[#2E8B57]"
              >
                Next Specials →
              </button>
            </div>
            <div className="mt-5 grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
              {rotatedSpecials.map((prod) => (
                <ProductCard key={`sp-${prod.id}`} product={prod} />
              ))}
            </div>
          </div>
        )}

        <div>
          <div className="flex items-end justify-between gap-4">
            <div>
              <h2 className="font-display text-2xl font-bold text-[#263238] sm:text-3xl">
                {user ? 'Chef Specials & Recommended For You' : 'Featured Kitchen Favorites'}
              </h2>
              <p className="mt-1 text-sm text-[#263238]/70">
                Personalized from your order history, wishlist, and live kitchen popularity.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActivePage('menu')}
              className="text-xs font-semibold text-[#2E8B57] hover:underline whitespace-nowrap shrink-0"
            >
              Open Full Menu →
            </button>
          </div>

          <div className="mt-6 grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
            {(recommendations.length > 0 ? recommendations : featured).slice(0, 8).map((prod) => (
              <ProductCard key={prod.id} product={prod} />
            ))}
          </div>
        </div>
      </section>

      {/* 4. FAST 3D DELIVERY SCOOTER ANIMATION */}
      <section className="mx-auto max-w-[1440px] px-4 sm:px-8">
        <DeliveryScooterStage />
      </section>

      {/* 5. SPECIAL OFFERS & APPROVED PHOTO-VERIFIED TESTIMONIALS */}
      <section id="offers-section" className="mx-auto max-w-[1440px] px-4 sm:px-8">
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
          {/* Active Coupons */}
          <div className="lg:col-span-6 space-y-4">
            <div>
              <h2 className="font-display text-2xl font-bold text-[#263238]">Special Offers &amp; Promo Codes</h2>
              <p className="mt-1 text-sm text-[#263238]/70">Copy a coupon code or share deals with friends to earn rewards.</p>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {coupons.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => {
                    navigator.clipboard?.writeText(c.code);
                    notifyToast(`Copied coupon ${c.code}`, 'success');
                  }}
                  className="flex flex-col justify-between rounded-2xl border border-[#263238]/10 bg-white p-4 text-left transition-colors hover:border-[#FF8C42]"
                >
                  <div className="flex items-center justify-between w-full">
                    <span className="font-mono text-sm font-bold text-[#2E8B57]">{c.code}</span>
                    <span className="font-mono text-xs font-semibold text-[#FF8C42]">
                      {c.discount_type === 'percentage' ? `${c.discount_value}% OFF` : `₹${c.discount_value} OFF`}
                    </span>
                  </div>
                  <p className="mt-2 text-xs text-[#263238]/75">{c.description}</p>
                </button>
              ))}
            </div>
            <SocialShareBar
              targetType="offer"
              targetId="promos"
              title="Save on fresh HarvestBasket meals with promo codes FRESH20 & WELCOME50!"
            />
          </div>

          {/* Verified Testimonials */}
          <div className="lg:col-span-6 space-y-4">
            <div>
              <h2 className="font-display text-2xl font-bold text-[#263238]">Verified Customer Testimonials</h2>
              <p className="mt-1 text-sm text-[#263238]/70">Approved reviews and diner photos from real completed orders.</p>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {testimonials.slice(0, 4).map((rev) => (
                <div key={rev.id} className="rounded-2xl border border-[#263238]/10 bg-white p-4 text-xs space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-[#263238]">{rev.reviewer_name}</span>
                    <span className="inline-flex items-center gap-0.5 font-mono text-[#FF8C42]">
                      <Star className="h-3.5 w-3.5 fill-[#FFD166] text-[#FFD166]" /> {Number(rev.rating).toFixed(1)}
                    </span>
                  </div>
                  <p className="text-[11px] font-medium text-[#2E8B57]">{rev.product_name}</p>
                  <p className="leading-relaxed text-[#263238]/80">"{rev.comment}"</p>
                  {rev.photo_url && (
                    <img
                      src={rev.photo_url}
                      alt={rev.product_name}
                      className="h-24 w-full rounded-xl object-cover"
                    />
                  )}
                </div>
              ))}
            </div>
            <SocialShareBar
              targetType="review"
              targetId="testimonials"
              title="See what diners love on HarvestBasket!"
            />
          </div>
        </div>
      </section>

      {/* MODERN FOOTER */}
      <footer className="border-t border-[#263238]/10 bg-white">
        <div className="mx-auto grid max-w-[1440px] grid-cols-1 gap-8 px-4 py-12 sm:grid-cols-4 sm:px-8">
          <div className="sm:col-span-2">
            <p className="font-display text-xl font-extrabold text-[#263238]">
              {settings?.shop_name || 'HarvestBasket'}
            </p>
            <p className="mt-2 max-w-md text-xs leading-relaxed text-[#263238]/70">
              {settings?.shop_address} · Support: {settings?.support_phone} · {settings?.support_email}
            </p>
            <button
              type="button"
              onClick={() => setQrModalOpen(true)}
              className="mt-3 inline-flex items-center gap-1.5 rounded-xl border border-[#263238]/15 px-3 py-2 text-xs font-semibold text-[#263238] hover:border-[#2E8B57]"
            >
              <QrCode className="h-3.5 w-3.5 text-[#2E8B57]" /> View Menu &amp; Table Ordering QR
            </button>
          </div>
          <div>
            <p className="text-xs font-bold text-[#263238]">Explore</p>
            <div className="mt-2 flex flex-col gap-1.5 text-xs text-[#263238]/75">
              <button type="button" onClick={() => setActivePage('menu')} className="text-left hover:text-[#2E8B57]">
                Full 160-Dish Menu
              </button>
              <button type="button" onClick={() => handleCategoryPick('biryani')} className="text-left hover:text-[#2E8B57]">
                Biryani &amp; Indian
              </button>
              <button type="button" onClick={() => handleCategoryPick('pizza')} className="text-left hover:text-[#2E8B57]">
                Artisan Pizza &amp; Burgers
              </button>
            </div>
          </div>
          <div>
            <p className="text-xs font-bold text-[#263238]">Portals</p>
            <div className="mt-2 flex flex-col gap-1.5 text-xs text-[#263238]/75">
              <button type="button" onClick={() => switchSandboxRole('customer')} className="text-left hover:text-[#2E8B57]">
                Customer Portal
              </button>
              <button type="button" onClick={() => switchSandboxRole('admin')} className="text-left hover:text-[#2E8B57]">
                Administrator Dashboard
              </button>
              <button type="button" onClick={() => switchSandboxRole('delivery')} className="text-left hover:text-[#2E8B57]">
                Delivery Staff Portal
              </button>
            </div>
          </div>
        </div>
      </footer>

      {qrModalOpen && (
        <MenuTableQrModal
          menuQrData={menuQrData}
          tableQrData={tableQrData}
          selectedTableQr={selectedTableQr}
          setSelectedTableQr={setSelectedTableQr}
          onActivateTable={(tbl) => {
            setActiveTableNumber(tbl);
            setQrModalOpen(false);
            notifyToast(`Switched to Dine-In Table #${tbl}`, 'success');
          }}
          onClose={() => setQrModalOpen(false)}
        />
      )}
    </div>
  );
};

const MenuTableQrModal = ({
  menuQrData,
  tableQrData,
  selectedTableQr,
  setSelectedTableQr,
  onActivateTable,
  onClose,
}) => {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#263238]/60 p-4 backdrop-blur-xs">
      <div className="relative w-full max-w-2xl rounded-3xl bg-[#FFF8ED] p-6 shadow-2xl">
        <button
          type="button"
          aria-label="Close QR Modal"
          onClick={onClose}
          className="absolute right-4 top-4 flex h-9 w-9 items-center justify-center rounded-full bg-white text-[#263238]"
        >
          <X className="h-4 w-4" />
        </button>
        <h3 className="font-display text-2xl font-bold text-[#263238]">Restaurant Menu &amp; Table Ordering QR</h3>
        <p className="mt-1 text-xs text-[#263238]/70">
          Scan or download HMAC-signed SVG QR codes for digital menu access or table dine-in ordering.
        </p>

        <div className="mt-5 grid grid-cols-1 gap-5 sm:grid-cols-2">
          <div className="rounded-2xl border border-[#263238]/10 bg-white p-4 text-center space-y-3">
            <p className="text-xs font-bold text-[#263238]">Digital Menu QR</p>
            {menuQrData && (
              <>
                <img
                  src={svgToDataUrl(menuQrData.qr_svg)}
                  alt="Restaurant Menu QR"
                  className="mx-auto h-40 w-40 rounded-xl border border-[#263238]/10 p-1"
                />
                <p className="font-mono text-[10px] text-[#263238]/60 break-all">{menuQrData.qr_token}</p>
                <button
                  type="button"
                  onClick={() => downloadSvgAsFile(menuQrData.qr_svg, 'harvestbasket-menu-qr.svg')}
                  className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-[#263238] py-2 text-xs font-semibold text-white"
                >
                  <Download className="h-3.5 w-3.5" /> Download Menu QR
                </button>
              </>
            )}
          </div>

          <div className="rounded-2xl border border-[#263238]/10 bg-white p-4 text-center space-y-3">
            <div className="flex items-center justify-between">
              <p className="text-xs font-bold text-[#263238]">Table Ordering QR</p>
              <select
                value={selectedTableQr}
                onChange={(e) => setSelectedTableQr(Number(e.target.value))}
                className="rounded-lg border border-[#263238]/15 bg-[#FFF8ED] px-2 py-1 text-xs font-semibold"
              >
                {[1, 2, 3, 4, 5, 6].map((n) => (
                  <option key={n} value={n}>
                    Table #{n}
                  </option>
                ))}
              </select>
            </div>
            {tableQrData && (
              <>
                <img
                  src={svgToDataUrl(tableQrData.qr_svg)}
                  alt={`Table ${tableQrData.table_number} QR`}
                  className="mx-auto h-40 w-40 rounded-xl border border-[#263238]/10 p-1"
                />
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      downloadSvgAsFile(tableQrData.qr_svg, `harvestbasket-table-${tableQrData.table_number}.svg`)
                    }
                    className="flex-1 inline-flex items-center justify-center gap-1 rounded-xl border border-[#263238]/15 py-2 text-xs font-semibold text-[#263238]"
                  >
                    <Download className="h-3.5 w-3.5" /> SVG
                  </button>
                  <button
                    type="button"
                    onClick={() => onActivateTable(tableQrData.table_number)}
                    className="flex-1 rounded-xl bg-[#2E8B57] py-2 text-xs font-semibold text-white"
                  >
                    Order for Table #{tableQrData.table_number}
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
