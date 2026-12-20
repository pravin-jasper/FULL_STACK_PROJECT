import React, { useEffect, useState } from 'react';
import { Clock, Flag, Heart, ImagePlus, ShoppingBag, Star, X } from 'lucide-react';
import { useApp } from '../context/AppContext';
import { apiRequest } from '../services/api';
import { SocialShareBar } from './SocialShareBar';

export const ProductDetailModal = () => {
  const {
    selectedProduct,
    setSelectedProduct,
    addToCart,
    toggleWishlist,
    wishlistIds,
    user,
    notifyToast,
  } = useApp();

  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(false);
  const [qty, setQty] = useState(1);
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState('');
  const [reviewPhotoUrl, setReviewPhotoUrl] = useState(null);
  const [submittingReview, setSubmittingReview] = useState(false);

  useEffect(() => {
    if (!selectedProduct) {
      setDetail(null);
      setReviewPhotoUrl(null);
      return;
    }
    setQty(1);
    setReviewPhotoUrl(null);
    setLoading(true);
    apiRequest(`/api/products/${selectedProduct.id}/`)
      .then((res) => setDetail(res))
      .catch(() => setDetail(selectedProduct))
      .finally(() => setLoading(false));
  }, [selectedProduct]);

  if (!selectedProduct) return null;
  const item = detail || selectedProduct;
  const isWishlisted = wishlistIds.has(item.id);
  const outOfStock = !item.is_available || item.stock <= 0;

  const handleReviewPhotoUpload = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!user) {
      notifyToast('Sign in to upload a review photo', 'info');
      return;
    }
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const res = await apiRequest('/api/reviews/upload-photo/', {
          method: 'POST',
          body: JSON.stringify({ data_url: reader.result, filename: file.name }),
        });
        setReviewPhotoUrl(res.photo_url);
        notifyToast('Dish photo uploaded for your review', 'success');
      } catch (err) {
        notifyToast(err instanceof Error ? err.message : 'Photo upload failed', 'error');
      }
    };
    reader.readAsDataURL(file);
  };

  const handleReviewSubmit = async (e) => {
    e.preventDefault();
    if (!user) {
      notifyToast('Sign in to post a review', 'info');
      return;
    }
    setSubmittingReview(true);
    try {
      await apiRequest('/api/reviews/', {
        method: 'POST',
        body: JSON.stringify({ product_id: item.id, rating, comment, photo_url: reviewPhotoUrl }),
      });
      notifyToast('Thank you for reviewing this dish!', 'success');
      setComment('');
      setReviewPhotoUrl(null);
      const refreshed = await apiRequest(`/api/products/${item.id}/`);
      setDetail(refreshed);
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Unable to submit review', 'error');
    } finally {
      setSubmittingReview(false);
    }
  };

  const handleReportReview = async (reviewId) => {
    if (!user) {
      notifyToast('Sign in to report inappropriate reviews', 'info');
      return;
    }
    try {
      await apiRequest(`/api/reviews/${reviewId}/report/`, {
        method: 'POST',
        body: JSON.stringify({ reason: 'Customer flagged for moderation' }),
      });
      notifyToast('Review flagged for admin moderation', 'info');
    } catch {
      notifyToast('Unable to report review', 'error');
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#263238]/60 p-4 backdrop-blur-xs">
      <div className="relative max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-3xl bg-[#FFF8ED] shadow-2xl">
        <button
          type="button"
          aria-label="Close product details"
          onClick={() => setSelectedProduct(null)}
          className="absolute right-4 top-4 z-10 flex h-10 w-10 items-center justify-center rounded-full bg-white text-[#263238] shadow-md hover:bg-[#FFF8ED]"
        >
          <X className="h-5 w-5" />
        </button>

        <div className="grid grid-cols-1 md:grid-cols-2">
          {/* Left Sticky Image */}
          <div className="bg-white p-6 flex flex-col justify-center gap-4">
            <img
              src={item.image_url}
              alt={item.name}
              referrerPolicy="no-referrer"
              className="aspect-[4/3] w-full rounded-2xl object-cover shadow-md"
            />
            <SocialShareBar
              targetType="product"
              targetId={item.id}
              title={`Try ${item.name} (₹${item.price}) on HarvestBasket!`}
            />
          </div>

          {/* Right Contiguous Purchase Module */}
          <div className="p-6 sm:p-8 flex flex-col justify-between">
            <div>
              <div className="flex flex-wrap items-center gap-2 text-xs text-[#263238]/70">
                <span className="font-semibold text-[#2E8B57]">{item.category_name}</span>
                <span>·</span>
                <span>{item.is_veg ? 'Pure Vegetarian' : 'Non-Vegetarian'}</span>
                <span>·</span>
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5" /> {item.prep_time_mins} mins
                </span>
              </div>

              <h2 className="mt-2 font-display text-2xl font-bold text-[#263238]">{item.name}</h2>

              <div className="mt-2 flex items-center gap-3 text-sm">
                <span className="inline-flex items-center gap-1 font-mono font-semibold text-[#263238]">
                  <Star className="h-4 w-4 fill-[#FFD166] text-[#FFD166]" />
                  {Number(item.rating).toFixed(1)}
                </span>
                <span className="text-[#263238]/60">({item.review_count} ratings)</span>
                <span className="text-[#263238]/60">· SKU {item.sku}</span>
              </div>

              <p className="mt-4 text-sm leading-relaxed text-[#263238]/80">{item.description}</p>

              <div className="mt-4 rounded-xl border border-[#263238]/10 bg-white p-3.5">
                <p className="text-xs font-semibold text-[#263238]">Ingredients</p>
                <p className="mt-1 text-xs leading-relaxed text-[#263238]/75">{item.ingredients}</p>
              </div>
            </div>

            <div className="mt-6 border-t border-[#263238]/10 pt-4">
              <div className="flex items-baseline justify-between">
                <div>
                  <span className="font-mono text-2xl font-bold text-[#263238] tabular-nums">
                    ₹{Number(item.price).toFixed(2)}
                  </span>
                  <span className="ml-2 text-xs text-[#263238]/60">
                    {outOfStock ? 'Currently Sold Out' : `${item.stock} servings in stock`}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => toggleWishlist(item.id)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[#263238]/15 bg-white px-3 py-2 text-xs font-semibold text-[#263238] hover:border-[#FF8C42]"
                >
                  <Heart className={`h-4 w-4 ${isWishlisted ? 'fill-[#FF8C42] text-[#FF8C42]' : ''}`} />
                  <span>{isWishlisted ? 'Saved' : 'Wishlist'}</span>
                </button>
              </div>

              <div className="mt-4 flex items-center gap-3">
                <div className="flex items-center rounded-xl border border-[#263238]/15 bg-white">
                  <button
                    type="button"
                    onClick={() => setQty((q) => Math.max(1, q - 1))}
                    className="px-3 py-2.5 text-sm font-semibold hover:bg-[#FFF8ED]"
                  >
                    −
                  </button>
                  <span className="w-8 text-center font-mono text-sm font-semibold">{qty}</span>
                  <button
                    type="button"
                    onClick={() => setQty((q) => Math.min(item.stock || 1, q + 1))}
                    className="px-3 py-2.5 text-sm font-semibold hover:bg-[#FFF8ED]"
                  >
                    +
                  </button>
                </div>

                <button
                  type="button"
                  disabled={outOfStock}
                  onClick={() => {
                    addToCart(item.id, qty);
                    setSelectedProduct(null);
                  }}
                  className={`flex flex-1 items-center justify-center gap-2 rounded-xl px-5 py-3 text-sm font-semibold text-white transition-all ${
                    outOfStock ? 'bg-[#263238]/30 cursor-not-allowed' : 'bg-[#2E8B57] hover:bg-[#247246]'
                  }`}
                >
                  <ShoppingBag className="h-4 w-4" />
                  <span>{outOfStock ? 'Out of Stock' : `Add to Basket · ₹${(item.price * qty).toFixed(0)}`}</span>
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* Verified Reviews Section */}
        <div className="border-t border-[#263238]/10 bg-white p-6 sm:p-8">
          <h3 className="font-display text-lg font-bold text-[#263238]">Customer Ratings &amp; Reviews</h3>
          {loading ? (
            <p className="mt-3 text-xs text-[#263238]/60">Loading dish details...</p>
          ) : (
            <div className="mt-4 grid grid-cols-1 gap-6 md:grid-cols-2">
              <div className="space-y-3">
                {item.reviews && item.reviews.length > 0 ? (
                  item.reviews.map((rev) => (
                    <div key={rev.id} className="rounded-xl bg-[#FFF8ED] p-3.5 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-[#263238]">{rev.reviewer_name}</span>
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold text-[#FF8C42]">★ {rev.rating}/5</span>
                          <button
                            type="button"
                            onClick={() => handleReportReview(rev.id)}
                            title="Report review"
                            className="text-[#263238]/40 hover:text-red-500"
                          >
                            <Flag className="h-3 w-3" />
                          </button>
                        </div>
                      </div>
                      <p className="mt-1.5 text-[#263238]/80">{rev.comment}</p>
                      {rev.photo_url && (
                        <img
                          src={rev.photo_url}
                          alt="Customer review"
                          className="mt-2 h-24 w-32 rounded-lg object-cover border border-[#263238]/10"
                        />
                      )}
                    </div>
                  ))
                ) : (
                  <p className="text-xs text-[#263238]/60">
                    No written reviews yet. Customers who order this dish can submit a verified review.
                  </p>
                )}
              </div>

              <form onSubmit={handleReviewSubmit} className="space-y-3 rounded-2xl border border-[#263238]/10 bg-[#FFF8ED] p-4">
                <p className="text-xs font-semibold text-[#263238]">Rate Purchased Dish</p>
                <div className="flex items-center gap-2">
                  {[1, 2, 3, 4, 5].map((s) => (
                    <button
                      key={s}
                      type="button"
                      onClick={() => setRating(s)}
                      className={`rounded-lg px-2.5 py-1 text-xs font-semibold ${
                        rating >= s ? 'bg-[#FFD166] text-[#263238]' : 'bg-white text-[#263238]/50'
                      }`}
                    >
                      ★ {s}
                    </button>
                  ))}
                </div>
                <textarea
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  rows={2}
                  placeholder="Share how fresh and flavorful this dish was..."
                  className="w-full rounded-xl border border-[#263238]/15 bg-white p-2.5 text-xs focus:border-[#2E8B57] focus:outline-none"
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-[#263238]/15 bg-white px-3 py-1.5 text-[11px] font-semibold text-[#2E8B57]">
                    <ImagePlus className="h-3.5 w-3.5" />
                    <span>{reviewPhotoUrl ? 'Photo Attached' : 'Attach Food Photo'}</span>
                    <input type="file" accept="image/*" onChange={handleReviewPhotoUpload} className="hidden" />
                  </label>
                  <button
                    type="submit"
                    disabled={submittingReview}
                    className="rounded-xl bg-[#263238] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1b2429] disabled:opacity-50"
                  >
                    {submittingReview ? 'Submitting...' : 'Submit Verified Review'}
                  </button>
                </div>
                {reviewPhotoUrl && (
                  <img
                    src={reviewPhotoUrl}
                    alt="Uploaded review preview"
                    className="h-20 w-28 rounded-lg object-cover border border-[#263238]/10"
                  />
                )}
              </form>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
