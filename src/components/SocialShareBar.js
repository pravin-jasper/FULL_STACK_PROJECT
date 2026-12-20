import React from 'react';
import { Copy, Share2 } from 'lucide-react';
import { useApp } from '../context/AppContext';
import { apiRequest } from '../services/api';

export const SocialShareBar = ({
  targetType,
  targetId = '',
  title,
  compact = false,
}) => {
  const { user, notifyToast } = useApp();

  const buildAbsoluteShareUrl = (relativeUrl) => {
    const base = window.location.origin;
    return `${base}${relativeUrl}`;
  };

  const handleShare = async (platform) => {
    try {
      const res = await apiRequest('/api/social/share/', {
        method: 'POST',
        body: JSON.stringify({
          target_type: targetType,
          target_id: String(targetId),
          platform,
        }),
      });
      const fullUrl = buildAbsoluteShareUrl(res.share_url);
      const caption = `${title}${res.referral_code ? ` (Use my HarvestBasket code ${res.referral_code})` : ''} — ${fullUrl}`;

      if (platform === 'copy' || platform === 'instagram') {
        await navigator.clipboard?.writeText(caption);
        notifyToast(
          platform === 'instagram'
            ? 'Copied Instagram caption & referral link! Paste into your Story or Bio.'
            : 'Share link copied to clipboard!',
          'success',
        );
        return;
      }

      const encodedUrl = encodeURIComponent(fullUrl);
      const encodedText = encodeURIComponent(title);
      const targets = {
        whatsapp: `https://wa.me/?text=${encodeURIComponent(caption)}`,
        facebook: `https://www.facebook.com/sharer/sharer.php?u=${encodedUrl}`,
        telegram: `https://t.me/share/url?url=${encodedUrl}&text=${encodedText}`,
        x: `https://twitter.com/intent/tweet?text=${encodedText}&url=${encodedUrl}`,
      };
      const shareHref = targets[platform];
      if (shareHref) {
        const anchor = document.createElement('a');
        anchor.href = shareHref;
        anchor.target = '_blank';
        anchor.rel = 'noopener noreferrer';
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        notifyToast(`Shared via ${platform.toUpperCase()}`, 'success');
      }
    } catch {
      notifyToast('Could not prepare share link', 'error');
    }
  };

  const platforms = [
    { id: 'whatsapp', label: 'WhatsApp' },
    { id: 'facebook', label: 'Facebook' },
    { id: 'instagram', label: 'Instagram' },
    { id: 'telegram', label: 'Telegram' },
    { id: 'x', label: 'X' },
    { id: 'copy', label: 'Copy Link' },
  ];

  return (
    <div className={compact ? 'flex flex-wrap items-center gap-1.5' : 'rounded-xl border border-[#263238]/10 bg-white p-3'}>
      {!compact && (
        <div className="mb-2 flex items-center justify-between text-[11px] font-semibold text-[#263238]">
          <span className="inline-flex items-center gap-1.5">
            <Share2 className="h-3.5 w-3.5 text-[#2E8B57]" /> Share &amp; Earn Rewards
          </span>
          {user?.referral_code && (
            <span className="font-mono text-[#2E8B57]">Ref: {user.referral_code}</span>
          )}
        </div>
      )}
      <div className="flex flex-wrap gap-1.5">
        {platforms.map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => handleShare(p.id)}
            className="inline-flex items-center gap-1 rounded-lg border border-[#263238]/12 bg-[#FFF8ED] px-2 py-1 text-[11px] font-semibold text-[#263238] transition-colors hover:border-[#2E8B57] hover:bg-[#2E8B57]/10"
          >
            {p.id === 'copy' && <Copy className="h-3 w-3" />}
            {p.label}
          </button>
        ))}
      </div>
    </div>
  );
};
