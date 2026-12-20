import React, { useState } from 'react';
import { Heart, Plus, Utensils } from 'lucide-react';
import { useApp } from '../context/AppContext';

export const ProductCard = ({ product }) => {
  const { addToCart, toggleWishlist, wishlistIds, setSelectedProduct } = useApp();
  const [imgFailed, setImgFailed] = useState(false);

  const isWishlisted = wishlistIds.has(product.id);
  const outOfStock = !product.is_available || product.stock <= 0;

  return (
    <article className="card-3d-hover group flex flex-col overflow-hidden rounded-2xl border border-[#263238]/10 bg-white">
      {/* Media Zone (65%+ visual impact, uniform 4:3) */}
      <div className="relative aspect-[4/3] w-full overflow-hidden bg-[#FFF8ED]">
        {!imgFailed ? (
          <img
            src={product.image_url}
            alt={product.name}
            referrerPolicy="no-referrer"
            onError={() => setImgFailed(true)}
            onClick={() => setSelectedProduct(product)}
            className="h-full w-full cursor-pointer object-cover transition-transform duration-300 group-hover:scale-105"
          />
        ) : (
          <div
            onClick={() => setSelectedProduct(product)}
            className="flex h-full w-full cursor-pointer flex-col items-center justify-center bg-gradient-to-br from-[#FFF8ED] to-[#FFE7C7] p-4 text-center"
          >
            <Utensils className="mb-2 h-8 w-8 text-[#2E8B57]" />
            <span className="text-xs font-semibold text-[#263238]">{product.name}</span>
          </div>
        )}

        <button
          type="button"
          aria-label={isWishlisted ? `Remove ${product.name} from wishlist` : `Save ${product.name} to wishlist`}
          onClick={(e) => {
            e.stopPropagation();
            toggleWishlist(product.id);
          }}
          className="absolute right-3 top-3 flex h-9 w-9 items-center justify-center rounded-full bg-white/90 text-[#263238] shadow-sm transition-colors hover:bg-white"
        >
          <Heart className={`h-4 w-4 ${isWishlisted ? 'fill-[#FF8C42] text-[#FF8C42]' : ''}`} />
        </button>
      </div>

      {/* Content Zone */}
      <div className="flex flex-1 flex-col justify-between p-4">
        <div>
          {/* Unboxed clean metadata with typographic separators */}
          <div className="flex flex-wrap items-center gap-1.5 text-xs text-[#263238]/65">
            <span className="inline-flex items-center gap-1 font-medium">
              <span
                className={`inline-block h-2 w-2 rounded-xs ${
                  product.is_veg ? 'bg-[#2E8B57]' : 'bg-[#C93B2B]'
                }`}
                aria-hidden="true"
              />
              {product.is_veg ? 'Veg' : 'Non-Veg'}
            </span>
            <span aria-hidden="true">·</span>
            <span>{product.category_name}</span>
            <span aria-hidden="true">·</span>
            <span>{product.prep_time_mins}m</span>
            <span aria-hidden="true">·</span>
            <span className="font-mono text-[#263238]">★ {Number(product.rating).toFixed(1)}</span>
          </div>

          <h3
            onClick={() => setSelectedProduct(product)}
            className="mt-1.5 cursor-pointer text-base font-semibold leading-snug text-[#263238] transition-colors group-hover:text-[#2E8B57]"
          >
            {product.name}
          </h3>

          <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-[#263238]/70">
            {product.description}
          </p>
        </div>

        <div className="mt-4 flex items-center justify-between gap-3 border-t border-[#263238]/8 pt-3">
          <div>
            <p className="font-mono text-base font-bold text-[#263238] tabular-nums">
              ₹{Number(product.price).toFixed(0)}
            </p>
            <p className="text-[11px] text-[#263238]/60">
              {outOfStock ? 'Out of stock' : `${product.stock} left`}
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setSelectedProduct(product)}
              className="rounded-lg border border-[#263238]/15 px-2.5 py-2 text-xs font-medium text-[#263238] transition-colors hover:bg-[#FFF8ED] whitespace-nowrap shrink-0"
            >
              Details
            </button>
            <button
              type="button"
              disabled={outOfStock}
              onClick={() => addToCart(product.id, 1)}
              className={`flex items-center gap-1 rounded-lg px-3.5 py-2 text-xs font-semibold text-white whitespace-nowrap shrink-0 transition-all ${
                outOfStock
                  ? 'cursor-not-allowed bg-[#263238]/30'
                  : 'bg-[#2E8B57] hover:bg-[#247246] cursor-pointer'
              }`}
            >
              <Plus className="h-3.5 w-3.5" />
              <span>{outOfStock ? 'Sold Out' : 'Add'}</span>
            </button>
          </div>
        </div>
      </div>
    </article>
  );
};
