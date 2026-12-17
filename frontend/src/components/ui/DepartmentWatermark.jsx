import React, { useState, useEffect } from 'react';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import { getDepartmentTheme } from '../../config/departmentThemes';

/**
 * Reusable centered photographic emblem watermark + ambient overlay for department dashboards.
 * Positioned strictly behind interactive UI layers (pointer-events: none).
 */
export const DepartmentWatermark = ({ department: departmentOverride, colorMode: modeOverride }) => {
  const ctx = useDepartmentTheme();
  const baseTheme = departmentOverride ? getDepartmentTheme(departmentOverride) : ctx.theme;
  const activeMode = modeOverride || ctx.colorMode || 'light';
  const isLight = activeMode === 'light';
  const watermark = baseTheme.watermark || {};

  const [imgSrc, setImgSrc] = useState(watermark.image);
  const [usingFallback, setUsingFallback] = useState(false);

  useEffect(() => {
    setImgSrc(watermark.image);
    setUsingFallback(false);
  }, [watermark.image]);

  const handleImageError = () => {
    if (!usingFallback && watermark.fallbackImage) {
      setUsingFallback(true);
      setImgSrc(watermark.fallbackImage);
    }
  };

  const pageBg = isLight ? baseTheme.light?.pageBg : baseTheme.dark?.pageBg;

  return (
    <div
      aria-hidden="true"
      className="dept-watermark-layer sticky top-0 z-0 h-0 overflow-visible"
    >
      {/* Subtle ambient background photography with mode-appropriate protective overlay */}
      <div className="relative h-[calc(100vh-3.5rem)] w-full overflow-hidden flex flex-col items-center justify-center px-4">
        {imgSrc && (
          <div
            className="absolute inset-0 bg-cover bg-center transition-all duration-500"
            style={{
              backgroundImage: `url(${imgSrc})`,
              opacity: isLight ? 0.065 : 0.14,
              filter: isLight ? 'saturate(0.85) contrast(1.02)' : 'brightness(0.55) contrast(1.08)',
            }}
          />
        )}
        <div
          className="absolute inset-0"
          style={{
            background: isLight
              ? `radial-gradient(circle at center, transparent 15%, ${pageBg || '#F8FAFC'} 85%)`
              : `radial-gradient(circle at center, rgba(10, 15, 28, 0.35) 10%, ${pageBg || '#0F172A'} 88%)`,
          }}
        />

        {/* Centered photographic emblem & watermark label */}
        <div className="relative flex flex-col items-center text-center max-w-[260px]">
          {imgSrc && (
            <img
              src={imgSrc}
              alt={watermark.alt || baseTheme.name}
              onError={handleImageError}
              loading="eager"
              decoding="async"
              className="dept-watermark-image rounded-2xl"
              style={{
                opacity: isLight ? watermark.lightOpacity : watermark.darkOpacity,
              }}
            />
          )}
          <span
            className="dept-watermark-label mt-2.5 text-[10px] sm:text-[11px] font-bold tracking-[0.26em] uppercase leading-snug"
            style={{
              color: isLight
                ? (baseTheme.light?.watermarkTextColor || baseTheme.primary)
                : (baseTheme.dark?.watermarkTextColor || baseTheme.darkAccent || baseTheme.accent),
              opacity: isLight ? watermark.lightTextOpacity : watermark.darkTextOpacity,
            }}
          >
            {watermark.text || baseTheme.name.toUpperCase()}
          </span>
        </div>
      </div>
    </div>
  );
};
