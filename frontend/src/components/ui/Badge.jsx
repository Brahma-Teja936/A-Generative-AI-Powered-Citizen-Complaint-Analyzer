import React from 'react';

export const StatusBadge = ({ status }) => {
  const styles = {
    SUBMITTED: 'bg-blue-950/60 text-blue-300 border-blue-800',
    TRANSLATION_PROCESSING: 'bg-sky-950/60 text-sky-300 border-sky-800',
    UNDER_REVIEW: 'bg-amber-950/60 text-amber-300 border-amber-800',
    EMERGENCY_REVIEW: 'bg-rose-950/80 text-rose-300 border-rose-600 font-bold animate-pulse',
    ASSIGNED: 'bg-indigo-950/60 text-indigo-300 border-indigo-800',
    AWAITING_ACKNOWLEDGEMENT: 'bg-amber-950/60 text-amber-300 border-amber-700',
    ACKNOWLEDGED: 'bg-cyan-950/60 text-cyan-300 border-cyan-700',
    ACCEPTED: 'bg-cyan-950/60 text-cyan-300 border-cyan-800',
    IN_PROGRESS: 'bg-purple-950/60 text-purple-300 border-purple-800',
    ON_HOLD: 'bg-orange-950/60 text-orange-300 border-orange-800',
    AWAITING_SUPER_ADMIN_REVIEW: 'bg-teal-950/60 text-teal-300 border-teal-700 font-semibold',
    AWAITING_SECONDARY_DEPARTMENT: 'bg-fuchsia-950/60 text-fuchsia-300 border-fuchsia-700 font-semibold',
    COMPLETED: 'bg-emerald-950/60 text-emerald-300 border-emerald-700',
    RESOLVED: 'bg-emerald-950/60 text-emerald-300 border-emerald-800',
    REOPENED: 'bg-purple-950/60 text-purple-300 border-purple-800',
    CLOSED: 'bg-slate-800 text-slate-300 border-slate-700',
    REJECTED: 'bg-rose-950/60 text-rose-300 border-rose-800',
    UNABLE_TO_COMPLETE: 'bg-rose-950/60 text-rose-300 border-rose-700',
  };

  return (
    <span
      data-badge={status || 'UNKNOWN'}
      className={`dept-badge inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border ${styles[status] || 'bg-slate-800 text-slate-300 border-slate-700'}`}
    >
      <span className="w-1.5 h-1.5 rounded-full mr-1.5 bg-current animate-pulse" />
      {status ? status.replace(/_/g, ' ') : 'UNKNOWN'}
    </span>
  );
};

export const SeverityBadge = ({ severity }) => {
  const styles = {
    CRITICAL: 'bg-rose-950 text-rose-300 border-rose-600 font-bold animate-pulse',
    HIGH: 'bg-orange-950/70 text-orange-300 border-orange-700',
    MEDIUM: 'bg-amber-950/70 text-amber-300 border-amber-700',
    LOW: 'bg-emerald-950/70 text-emerald-300 border-emerald-700'
  };

  return (
    <span
      data-badge={severity || 'MEDIUM'}
      className={`dept-badge inline-flex items-center px-2.5 py-0.5 rounded-md text-xs font-medium border ${styles[severity] || 'bg-slate-800 text-slate-300 border-slate-700'}`}
    >
      {severity === 'CRITICAL' && <span className="mr-1">🚨</span>}
      {severity || 'MEDIUM'}
    </span>
  );
};

export const PriorityBadge = ({ priority }) => {
  const styles = {
    CRITICAL: 'bg-red-950 text-red-300 border-red-700',
    'VERY HIGH': 'bg-rose-950 text-rose-300 border-rose-700',
    HIGH: 'bg-amber-950 text-amber-300 border-amber-700',
    MEDIUM: 'bg-blue-950 text-blue-300 border-blue-700',
    LOW: 'bg-slate-800 text-slate-300 border-slate-700'
  };

  return (
    <span
      data-badge={priority || 'MEDIUM'}
      className={`dept-badge inline-flex items-center px-2.5 py-0.5 rounded-md text-xs font-medium border ${styles[priority] || 'bg-slate-800 text-slate-300 border-slate-700'}`}
    >
      Priority: {priority || 'MEDIUM'}
    </span>
  );
};

export const UrgencyBadge = ({ urgency }) => {
  const norm = (urgency || 'ROUTINE').toUpperCase();
  const styles = {
    CRITICAL: 'bg-red-950 text-red-300 border-red-600 font-bold',
    IMMEDIATE: 'bg-red-950 text-red-300 border-red-600 font-bold',
    'VERY HIGH': 'bg-rose-950 text-rose-300 border-rose-700 font-bold',
    'WITHIN 24 HOURS': 'bg-orange-950 text-orange-300 border-orange-700',
    'WITHIN 3 DAYS': 'bg-amber-950 text-amber-300 border-amber-700',
    'WITHIN 7 DAYS': 'bg-blue-950 text-blue-300 border-blue-700',
    ROUTINE: 'bg-slate-800 text-slate-300 border-slate-700'
  };

  const badgeKey = norm === 'VERY HIGH' ? 'VERY HIGH' : norm;

  return (
    <span
      data-badge={badgeKey}
      className={`dept-badge inline-flex items-center px-2 py-0.5 rounded text-xs font-mono border ${styles[norm] || 'bg-slate-800 text-slate-300 border-slate-700'}`}
    >
      ⏱️ {urgency || 'ROUTINE'}
    </span>
  );
};

export const HandoverBadge = ({ status }) => {
  if (!status) return null;
  const styles = {
    'Transfer Pending Acknowledgement': 'bg-amber-950/70 text-amber-300 border-amber-700 font-semibold',
    'Acknowledged': 'bg-cyan-950/70 text-cyan-300 border-cyan-700 font-semibold',
    'Acknowledgement Overdue': 'bg-rose-950 text-rose-300 border-rose-600 font-bold animate-pulse',
    'Acceptance Rejected': 'bg-rose-950/80 text-rose-300 border-rose-700 font-semibold',
    'Reassignment Required': 'bg-orange-950/80 text-orange-300 border-orange-700 font-bold',
    'Transfer Completed': 'bg-emerald-950/70 text-emerald-300 border-emerald-700 font-semibold',
  };

  return (
    <span
      data-badge={status}
      className={`dept-badge inline-flex items-center px-2.5 py-0.5 rounded-md text-xs border ${styles[status] || 'bg-slate-800 text-slate-300 border-slate-700'}`}
    >
      ⇄ {status}
    </span>
  );
};

export const RecoveryBadge = ({ status }) => {
  const styles = {
    'Pending Verification': 'bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950/70 dark:text-amber-300 dark:border-amber-700',
    'Under Review': 'bg-indigo-100 text-indigo-800 border-indigo-300 dark:bg-indigo-950/70 dark:text-indigo-300 dark:border-indigo-700',
    'Verified': 'bg-cyan-100 text-cyan-800 border-cyan-300 dark:bg-cyan-950/70 dark:text-cyan-300 dark:border-cyan-700',
    'Rejected': 'bg-rose-100 text-rose-800 border-rose-300 dark:bg-rose-950/70 dark:text-rose-300 dark:border-rose-700',
    'Password Reset Completed': 'bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950/70 dark:text-emerald-300 dark:border-emerald-700',
  };

  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-semibold border whitespace-nowrap ${
        styles[status] || 'bg-slate-100 text-slate-700 border-slate-300 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700'
      }`}
    >
      {status || 'Pending Verification'}
    </span>
  );
};
