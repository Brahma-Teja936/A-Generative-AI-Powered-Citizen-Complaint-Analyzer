import React, { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { MapContainer, TileLayer, CircleMarker, Popup } from 'react-leaflet';
import { MapPin, ExternalLink } from 'lucide-react';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';

const SEVERITY_COLORS = {
  CRITICAL: '#DC2626',
  HIGH: '#EA580C',
  MEDIUM: '#D97706',
  LOW: '#16A34A',
};

export const DepartmentHotspotMap = ({ points = [], title, subtitle, heightClass = 'h-72' }) => {
  const { theme, palette, isLight } = useDepartmentTheme();

  const validPoints = useMemo(
    () =>
      (points || []).filter(
        (p) =>
          typeof p.latitude === 'number' &&
          typeof p.longitude === 'number' &&
          !Number.isNaN(p.latitude) &&
          !Number.isNaN(p.longitude)
      ),
    [points]
  );

  const center = useMemo(() => {
    if (validPoints.length === 0) return [17.385, 78.4867];
    const lat = validPoints.reduce((acc, p) => acc + p.latitude, 0) / validPoints.length;
    const lng = validPoints.reduce((acc, p) => acc + p.longitude, 0) / validPoints.length;
    return [lat, lng];
  }, [validPoints]);

  return (
    <div className="dept-panel rounded-2xl p-4 sm:p-5 flex flex-col">
      <div className="flex items-start justify-between gap-3 mb-3">
        <div>
          <h3 className="text-sm font-bold flex items-center space-x-2" style={{ color: palette.textPrimary }}>
            <MapPin className="w-4 h-4 shrink-0" style={{ color: theme.accent }} />
            <span>{title || 'Department Hotspot Map'}</span>
          </h3>
          {subtitle && (
            <p className="text-[11px] mt-0.5" style={{ color: palette.textMuted }}>
              {subtitle}
            </p>
          )}
        </div>
        <span
          className="text-[10px] font-mono px-2 py-0.5 rounded-full border shrink-0"
          style={{
            backgroundColor: palette.badgeBg,
            color: palette.badgeText,
            borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
          }}
        >
          {validPoints.length} Pin{validPoints.length === 1 ? '' : 's'}
        </span>
      </div>

      <div
        className={`relative ${heightClass} w-full rounded-xl overflow-hidden border`}
        style={{ borderColor: palette.border }}
      >
        <MapContainer
          center={center}
          zoom={validPoints.length > 0 ? 12 : 11}
          scrollWheelZoom={false}
          className="h-full w-full"
        >
          <TileLayer
            attribution="&copy; OpenStreetMap contributors"
            url={
              isLight
                ? 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png'
                : 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png'
            }
          />
          {validPoints.map((pt) => {
            const markerColor = SEVERITY_COLORS[pt.severity] || theme.primary;
            return (
              <CircleMarker
                key={pt.complaint_id}
                center={[pt.latitude, pt.longitude]}
                radius={pt.severity === 'CRITICAL' ? 10 : 7}
                pathOptions={{
                  color: markerColor,
                  fillColor: markerColor,
                  fillOpacity: 0.72,
                  weight: 2,
                }}
              >
                <Popup>
                  <div className="text-xs space-y-1 min-w-[180px] text-slate-900">
                    <div className="font-mono font-bold text-slate-800">{pt.complaint_id}</div>
                    <div className="font-semibold">{pt.title}</div>
                    <div className="text-[11px] text-slate-600">{pt.address}</div>
                    <div className="text-[10px] font-mono uppercase">
                      {pt.severity} · {pt.status?.replace('_', ' ')}
                    </div>
                    <Link
                      to={`/department/complaints/${pt.complaint_id}`}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold text-blue-600 hover:underline pt-1"
                    >
                      <span>Inspect Case</span>
                      <ExternalLink className="w-3 h-3" />
                    </Link>
                  </div>
                </Popup>
              </CircleMarker>
            );
          })}
        </MapContainer>

        {validPoints.length === 0 && (
          <div
            className="pointer-events-none absolute bottom-3 left-3 right-3 z-[400] px-3 py-2 rounded-xl border text-[11px] backdrop-blur-md"
            style={{
              backgroundColor: palette.surfaceBg,
              borderColor: palette.border,
              color: palette.textSecondary,
            }}
          >
            No geocoded incidents assigned yet. Live citizen GPS coordinates automatically appear on this map.
          </div>
        )}
      </div>
    </div>
  );
};
