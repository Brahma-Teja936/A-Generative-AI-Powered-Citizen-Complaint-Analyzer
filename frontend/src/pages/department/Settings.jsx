import React, { useState, useEffect } from 'react';
import api from '../../services/api';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import { Button } from '../../components/ui/Button';
import { Settings, Sun, Moon, Save, Plus, X, CheckCircle2, AlertCircle } from 'lucide-react';

export const DepartmentSettings = () => {
  const { theme, palette, isLight, setColorMode } = useDepartmentTheme();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  const [personnel, setPersonnel] = useState('');
  const [vehicles, setVehicles] = useState('');
  const [units, setUnits] = useState('');
  const [facilities, setFacilities] = useState([]);
  const [newFacility, setNewFacility] = useState('');
  const [emailNotifications, setEmailNotifications] = useState(true);
  const [criticalAlerts, setCriticalAlerts] = useState(true);

  useEffect(() => {
    const loadSettings = async () => {
      try {
        const res = await api.get('/department/settings');
        const s = res.data?.settings || {};
        if (s.personnel_on_duty !== undefined) setPersonnel(String(s.personnel_on_duty));
        if (s.vehicles_available !== undefined) setVehicles(String(s.vehicles_available));
        if (s.operational_units !== undefined) setUnits(String(s.operational_units));
        if (Array.isArray(s.facilities)) setFacilities(s.facilities);
        if (typeof s.email_notifications === 'boolean') setEmailNotifications(s.email_notifications);
        if (typeof s.critical_escalation_alerts === 'boolean') setCriticalAlerts(s.critical_escalation_alerts);
      } catch (err) {
        console.error(err);
      } finally {
        setLoading(false);
      }
    };
    loadSettings();
  }, []);

  const addFacility = () => {
    const clean = newFacility.trim();
    if (clean && !facilities.includes(clean)) {
      setFacilities([...facilities, clean]);
      setNewFacility('');
    }
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setStatusMsg('');
    setErrorMsg('');
    try {
      await api.put('/department/settings', {
        personnel_on_duty: personnel === '' ? null : Number(personnel),
        vehicles_available: vehicles === '' ? null : Number(vehicles),
        operational_units: units === '' ? null : Number(units),
        facilities,
        email_notifications: emailNotifications,
        critical_escalation_alerts: criticalAlerts,
      });
      setStatusMsg('Department operational settings saved cleanly.');
    } catch (err) {
      setErrorMsg(err.response?.data?.error || 'Failed to save settings.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-3xl mx-auto space-y-5">
      <div className="dept-header-banner rounded-2xl p-5">
        <span
          className="inline-block text-[10px] font-mono font-bold uppercase px-2 py-0.5 rounded border mb-1"
          style={{
            backgroundColor: palette.badgeBg,
            color: palette.badgeText,
            borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
          }}
        >
          {theme.name}
        </span>
        <h2 className="text-xl sm:text-2xl font-extrabold flex items-center gap-2" style={{ color: palette.textPrimary }}>
          <Settings className="w-5 h-5" style={{ color: theme.accent }} />
          <span>Department Preferences &amp; Resource Capacity</span>
        </h2>
        <p className="text-xs mt-1" style={{ color: palette.textSecondary }}>
          Manage theme appearance, station/facility directories, and active fleet &amp; crew counts shown on your Workstation Dashboard
        </p>
      </div>

      {/* Theme Mode Card */}
      <div className="dept-panel rounded-2xl p-5 space-y-3">
        <h3 className="text-sm font-bold" style={{ color: palette.textPrimary }}>
          Universal Interface Appearance
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <button
            type="button"
            onClick={() => setColorMode('light')}
            className="p-4 rounded-xl border text-left transition flex items-center justify-between"
            style={
              isLight
                ? {
                    backgroundColor: palette.badgeBg,
                    borderColor: theme.primary,
                    color: palette.textPrimary,
                  }
                : {
                    backgroundColor: palette.subtleBg,
                    borderColor: palette.border,
                    color: palette.textSecondary,
                  }
            }
          >
            <div>
              <div className="font-bold flex items-center gap-2">
                <Sun className="w-4 h-4" style={{ color: theme.accent }} />
                <span>Light Theme</span>
              </div>
              <div className="text-[11px] mt-0.5" style={{ color: palette.textMuted }}>
                Clean white cards &amp; light pastel backdrop
              </div>
            </div>
            {isLight && <CheckCircle2 className="w-4 h-4 shrink-0" style={{ color: theme.primary }} />}
          </button>

          <button
            type="button"
            onClick={() => setColorMode('dark')}
            className="p-4 rounded-xl border text-left transition flex items-center justify-between"
            style={
              !isLight
                ? {
                    backgroundColor: palette.badgeBg,
                    borderColor: theme.primary,
                    color: palette.textPrimary,
                  }
                : {
                    backgroundColor: palette.subtleBg,
                    borderColor: palette.border,
                    color: palette.textSecondary,
                  }
            }
          >
            <div>
              <div className="font-bold flex items-center gap-2">
                <Moon className="w-4 h-4" style={{ color: theme.accent }} />
                <span>Dark Theme</span>
              </div>
              <div className="text-[11px] mt-0.5" style={{ color: palette.textMuted }}>
                Glassmorphism surfaces &amp; darkened backdrop
              </div>
            </div>
            {!isLight && <CheckCircle2 className="w-4 h-4 shrink-0" style={{ color: theme.accent }} />}
          </button>
        </div>
      </div>

      {/* Operational Capacity Form */}
      <form onSubmit={handleSave} className="dept-panel rounded-2xl p-5 space-y-4 text-xs">
        <h3 className="text-sm font-bold" style={{ color: palette.textPrimary }}>
          Live Unit Roster &amp; Facility Directory
        </h3>

        {statusMsg && (
          <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/40 text-emerald-600 dark:text-emerald-300 flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{statusMsg}</span>
          </div>
        )}
        {errorMsg && (
          <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/40 text-rose-600 dark:text-rose-300 flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        {loading ? (
          <div className="py-8 text-center" style={{ color: palette.textMuted }}>
            Loading saved configuration...
          </div>
        ) : (
          <>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block font-semibold mb-1" style={{ color: palette.textSecondary }}>
                  Personnel / Officers / Staff on Duty
                </label>
                <input
                  type="number"
                  min="0"
                  value={personnel}
                  onChange={(e) => setPersonnel(e.target.value)}
                  placeholder="Unset"
                  className="dept-input w-full p-2.5 rounded-xl outline-none"
                />
              </div>
              <div>
                <label className="block font-semibold mb-1" style={{ color: palette.textSecondary }}>
                  Vehicles / Fleet Available
                </label>
                <input
                  type="number"
                  min="0"
                  value={vehicles}
                  onChange={(e) => setVehicles(e.target.value)}
                  placeholder="Unset"
                  className="dept-input w-full p-2.5 rounded-xl outline-none"
                />
              </div>
              <div>
                <label className="block font-semibold mb-1" style={{ color: palette.textSecondary }}>
                  Operational Units / Assets
                </label>
                <input
                  type="number"
                  min="0"
                  value={units}
                  onChange={(e) => setUnits(e.target.value)}
                  placeholder="Unset"
                  className="dept-input w-full p-2.5 rounded-xl outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block font-semibold mb-1" style={{ color: palette.textSecondary }}>
                Registered Stations / Substations / Parks / Facilities
              </label>
              <div className="flex gap-2 mb-2">
                <input
                  type="text"
                  value={newFacility}
                  onChange={(e) => setNewFacility(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      addFacility();
                    }
                  }}
                  placeholder="e.g. Central Station Zone A"
                  className="dept-input flex-1 p-2.5 rounded-xl outline-none"
                />
                <Button type="button" variant="secondary" size="sm" onClick={addFacility}>
                  <Plus className="w-3.5 h-3.5 mr-1" />
                  <span>Add</span>
                </Button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {facilities.length === 0 ? (
                  <span className="text-[11px]" style={{ color: palette.textMuted }}>
                    No facilities registered yet.
                  </span>
                ) : (
                  facilities.map((fac) => (
                    <span
                      key={fac}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px]"
                      style={{
                        backgroundColor: palette.subtleBg,
                        borderColor: palette.border,
                        color: palette.textPrimary,
                      }}
                    >
                      <span>{fac}</span>
                      <button
                        type="button"
                        onClick={() => setFacilities(facilities.filter((f) => f !== fac))}
                        className="hover:text-rose-500"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </span>
                  ))
                )}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
              <label
                className="flex items-center justify-between p-3 rounded-xl border cursor-pointer"
                style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
              >
                <span className="font-medium" style={{ color: palette.textPrimary }}>
                  Dispatch Email Alerts
                </span>
                <input
                  type="checkbox"
                  checked={emailNotifications}
                  onChange={(e) => setEmailNotifications(e.target.checked)}
                  className="w-4 h-4 accent-current"
                />
              </label>

              <label
                className="flex items-center justify-between p-3 rounded-xl border cursor-pointer"
                style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
              >
                <span className="font-medium" style={{ color: palette.textPrimary }}>
                  Critical Incident Escalation Highlight
                </span>
                <input
                  type="checkbox"
                  checked={criticalAlerts}
                  onChange={(e) => setCriticalAlerts(e.target.checked)}
                  className="w-4 h-4 accent-current"
                />
              </label>
            </div>

            <div className="pt-2">
              <Button type="submit" variant="department" loading={saving}>
                <Save className="w-3.5 h-3.5 mr-1.5" />
                <span>Save Department Settings</span>
              </Button>
            </div>
          </>
        )}
      </form>
    </div>
  );
};
