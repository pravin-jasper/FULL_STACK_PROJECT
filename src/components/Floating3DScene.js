import React, { useState } from 'react';
import { motion } from 'motion/react';

export const Hero3DStage = () => {
  const [tilt, setTilt] = useState({ x: 0, y: 0 });

  const handleMouseMove = (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const px = (e.clientX - rect.left) / rect.width - 0.5;
    const py = (e.clientY - rect.top) / rect.height - 0.5;
    setTilt({ x: -py * 10, y: px * 12 });
  };

  const resetTilt = () => setTilt({ x: 0, y: 0 });

  return (
    <div
      onMouseMove={handleMouseMove}
      onMouseLeave={resetTilt}
      className="relative perspective-1200 flex items-center justify-center py-4"
    >
      {/* Ambient soft studio glow */}
      <div className="pointer-events-none absolute inset-6 rounded-[36px] bg-gradient-to-br from-[#FFD166]/35 via-[#FF8C42]/15 to-[#2E8B57]/20 blur-2xl" />

      {/* Main 3D tilted hero photography frame */}
      <motion.div
        animate={{ rotateX: tilt.x, rotateY: tilt.y }}
        transition={{ type: 'spring', stiffness: 160, damping: 18 }}
        className="preserve-3d relative w-full overflow-hidden rounded-[32px] border border-[#263238]/10 bg-[#FFF8ED] shadow-[0_32px_64px_-18px_rgba(38,50,56,0.22)]"
      >
        <img
          src="/src/assets/images/hero_3d_grocery_feast_1797061010448.jpg"
          alt="3D floating woven food basket overflowing with mangoes, avocados, biryani, and pizza"
          referrerPolicy="no-referrer"
          className="h-[340px] w-full object-cover sm:h-[420px] lg:h-[460px]"
        />

        {/* Subtle bottom scrim for realistic lighting */}
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-24 bg-gradient-to-t from-[#263238]/30 to-transparent" />
      </motion.div>

      {/* Floating 3D Mango */}
      <div
        className="animate-float-3d pointer-events-none absolute -left-3 top-6 hidden sm:block"
        style={{ transform: 'translateZ(40px)' }}
      >
        <svg width="66" height="66" viewBox="0 0 80 80" aria-hidden="true" className="drop-shadow-xl">
          <defs>
            <radialGradient id="mango3d" cx="35%" cy="30%" r="70%">
              <stop offset="0%" stopColor="#FFE17D" />
              <stop offset="55%" stopColor="#FF9E3D" />
              <stop offset="100%" stopColor="#D95D24" />
            </radialGradient>
          </defs>
          <path d="M22 28 C28 12 52 10 60 28 C66 44 52 68 34 68 C18 68 14 48 22 28 Z" fill="url(#mango3d)" />
          <path d="M40 16 Q54 4 62 12 Q52 22 40 16 Z" fill="#2E8B57" />
          <ellipse cx="34" cy="30" rx="7" ry="12" fill="#FFFFFF" opacity="0.28" transform="rotate(-18 34 30)" />
        </svg>
      </div>

      {/* Floating 3D Avocado */}
      <div className="animate-bounce-fruit pointer-events-none absolute -right-2 top-10 hidden sm:block">
        <svg width="64" height="64" viewBox="0 0 80 80" aria-hidden="true" className="drop-shadow-xl">
          <path d="M40 12 C54 12 62 34 60 52 C58 66 22 66 20 52 C18 34 26 12 40 12 Z" fill="#215E38" />
          <path d="M40 17 C51 17 57 35 55 50 C53 61 27 61 25 50 C23 35 29 17 40 17 Z" fill="#C9E265" />
          <circle cx="40" cy="46" r="10" fill="#7A4424" />
          <circle cx="37" cy="43" r="3" fill="#B5754A" opacity="0.55" />
        </svg>
      </div>

      {/* Floating 3D Cherry Tomato */}
      <div className="animate-float-slow pointer-events-none absolute -bottom-3 left-8 hidden sm:block">
        <svg width="56" height="56" viewBox="0 0 70 70" aria-hidden="true" className="drop-shadow-xl">
          <defs>
            <radialGradient id="tom3d" cx="35%" cy="30%" r="70%">
              <stop offset="0%" stopColor="#FF8A75" />
              <stop offset="55%" stopColor="#E63928" />
              <stop offset="100%" stopColor="#9E1B12" />
            </radialGradient>
          </defs>
          <circle cx="35" cy="38" r="22" fill="url(#tom3d)" />
          <path d="M35 16 L28 10 L35 14 L42 10 Z" fill="#2E8B57" />
          <ellipse cx="27" cy="29" rx="5" ry="3.5" fill="#FFFFFF" opacity="0.45" transform="rotate(-25 27 29)" />
        </svg>
      </div>

      {/* Animated Rotating Shopping Cart Wheel Emblem */}
      <div className="absolute -bottom-4 right-6 flex items-center gap-3 rounded-2xl border border-[#263238]/10 bg-white/95 px-4 py-2.5 shadow-lg backdrop-blur-md">
        <svg width="34" height="34" viewBox="0 0 40 40" aria-hidden="true" className="shrink-0">
          <path
            d="M4 8 H10 L14 25 H31 L35 13 H12"
            fill="none"
            stroke="#2E8B57"
            strokeWidth="2.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <g className="animate-wheel-spin" style={{ transformOrigin: '16px 32px' }}>
            <circle cx="16" cy="32" r="3.5" fill="#FF8C42" />
            <line x1="16" y1="28.5" x2="16" y2="35.5" stroke="#263238" strokeWidth="1" />
          </g>
          <g className="animate-wheel-spin" style={{ transformOrigin: '29px 32px' }}>
            <circle cx="29" cy="32" r="3.5" fill="#FF8C42" />
            <line x1="29" y1="28.5" x2="29" y2="35.5" stroke="#263238" strokeWidth="1" />
          </g>
        </svg>
        <div className="text-xs">
          <p className="font-semibold text-[#263238]">Express Fresh Basket</p>
          <p className="font-mono text-[11px] text-[#2E8B57]">Avg. 24 min dispatch</p>
        </div>
      </div>
    </div>
  );
};

export const DeliveryScooterStage = () => {
  return (
    <div className="relative overflow-hidden rounded-[28px] border border-[#263238]/10 bg-white p-6 shadow-sm sm:p-8">
      <div className="grid grid-cols-1 items-center gap-8 lg:grid-cols-12">
        <div className="lg:col-span-6 space-y-4">
          <p className="text-xs font-semibold tracking-wide text-[#2E8B57]">
            Live Kitchen-to-Door Dispatch
          </p>
          <h2 className="font-display text-3xl font-bold tracking-tight text-[#263238] text-balance">
            Hot dishes in insulated boxes, tracked live via Django REST API.
          </h2>
          <p className="text-sm leading-relaxed text-[#263238]/75">
            Every order moves through six verified kitchen and rider milestones without requiring manual page refresh.
            Watch your order transition from Placed to Confirmed, Preparing, Ready for Pickup, Out for Delivery, and Delivered.
          </p>

          <div className="grid grid-cols-3 gap-3 pt-2">
            <div className="rounded-xl bg-[#FFF8ED] p-3">
              <p className="font-mono text-lg font-semibold text-[#263238] tabular-nums">160</p>
              <p className="text-xs text-[#263238]/70">Live SQLite Dishes</p>
            </div>
            <div className="rounded-xl bg-[#FFF8ED] p-3">
              <p className="font-mono text-lg font-semibold text-[#2E8B57] tabular-nums">₹499+</p>
              <p className="text-xs text-[#263238]/70">Free Delivery</p>
            </div>
            <div className="rounded-xl bg-[#FFF8ED] p-3">
              <p className="font-mono text-lg font-semibold text-[#FF8C42] tabular-nums">6-Step</p>
              <p className="text-xs text-[#263238]/70">Live Tracking</p>
            </div>
          </div>
        </div>

        <div className="lg:col-span-6 relative">
          <div className="animate-scooter-drive relative overflow-hidden rounded-2xl bg-[#FFF8ED]">
            <img
              src="/src/assets/images/delivery_scooter_3d_1797061009404.jpg"
              alt="3D green and orange electric food delivery scooter"
              referrerPolicy="no-referrer"
              className="h-[260px] w-full object-cover sm:h-[300px]"
            />
          </div>
          {/* Animated road track below scooter */}
          <div className="mt-3 overflow-hidden rounded-full bg-[#263238] py-1.5">
            <div className="animate-road-scroll flex w-[200%] items-center gap-6 px-4">
              {Array.from({ length: 18 }).map((_, i) => (
                <span key={i} className="h-1 w-8 shrink-0 rounded-full bg-[#FFD166]" />
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
