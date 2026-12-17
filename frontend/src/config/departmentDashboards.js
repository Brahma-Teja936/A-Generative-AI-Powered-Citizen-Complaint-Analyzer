/**
 * Centralized Dashboard Specification for the Seven CivicAI Smart City Departments.
 * Every metric, chart, map, and panel binds to live backend endpoints without fabricated stats.
 */

export const SEVEN_DEPARTMENTS = [
  'Fire & Emergency Services',
  'Electricity & Power',
  'Public Safety & Police',
  'Roads & Infrastructure',
  'Water Supply & Sewerage',
  'Public Health & Sanitation',
  'Town Planning & Parks',
];

export const DEPARTMENT_DASHBOARD_CONFIGS = {
  'Fire & Emergency Services': {
    department: 'Fire & Emergency Services',
    heroTitle: 'Fire & Emergency Command Workstation',
    heroSubtitle:
      'Real-time structural fire dispatch, rescue squad coordination, and rapid emergency hazard clearance.',
    mapTitle: 'Emergency Hotspot Map',
    mapSubtitle: 'Live geocoded fire & rescue incident coordinates assigned to your command',
    charts: {
      distributionTitle: 'Emergency Incident Distribution',
      dailyTrendTitle: 'Daily Emergency Response Trend',
      performanceTitle: 'Emergency Resolution Performance',
      analysisTitle: 'Incident Severity Analysis',
    },
    kpis: [
      { key: 'total_workload', label: 'Active Emergency Incidents', source: 'stats', tone: 'accent', link: '/department/complaints' },
      { key: 'today_count', label: 'Emergency Calls Today', source: 'stats', tone: 'primary', link: '/department/complaints' },
      { key: 'resolved', label: 'Resolved Incidents', source: 'stats', tone: 'success', link: '/department/all-complaints' },
      { key: 'avg_resolution_hours', label: 'Average Response Time', source: 'stats', suffix: 'h', fallback: 'No resolved data', tone: 'info' },
      { key: 'personnel_on_duty', label: 'Fire Personnel on Duty', source: 'setting', fallback: 'Configure', tone: 'primary', link: '/department/settings' },
      { key: 'vehicles_available', label: 'Fire Vehicles Available', source: 'setting', fallback: 'Configure', tone: 'primary', link: '/department/settings' },
      { key: 'critical', label: 'Critical Incidents', source: 'stats', tone: 'danger', pulse: true, link: '/department/complaints?severity=CRITICAL' },
    ],
    panels: [
      { title: 'Fire Station Locations', type: 'facilities', emptyText: 'Add fire station zones in Settings or receive geocoded alerts.' },
      { title: 'Fire Engine Availability', type: 'resource_status', resourceKey: 'vehicles_available', label: 'Fire Engines Ready' },
      { title: 'Rescue Team Status', type: 'work_orders', emptyText: 'No active rescue dispatches queued.' },
    ],
    activitiesTitle: 'Recent Emergency Activities',
  },

  'Electricity & Power': {
    department: 'Electricity & Power',
    heroTitle: 'Electricity & Power Grid Workstation',
    heroSubtitle:
      'Monitor feeder faults, downed power lines, transformer loads, and substation repair dispatches.',
    mapTitle: 'Power Outage Locations',
    mapSubtitle: 'Live geocoded power outage & line-hazard reports across city feeders',
    charts: {
      distributionTitle: 'Electricity Complaint Distribution',
      dailyTrendTitle: 'Daily Power Outage Trend',
      performanceTitle: 'Transformer Performance',
      analysisTitle: 'Maintenance Resolution Trend',
    },
    kpis: [
      { key: 'total_workload', label: 'Active Electricity Complaints', source: 'stats', tone: 'accent', link: '/department/complaints' },
      { key: 'today_count', label: 'Power Outages Today', source: 'stats', tone: 'primary', link: '/department/complaints' },
      { key: 'resolved', label: 'Resolved Complaints', source: 'stats', tone: 'success', link: '/department/all-complaints' },
      { key: 'operational_units', label: 'Transformers Operational', source: 'setting', fallback: 'Configure', tone: 'info', link: '/department/settings' },
      { key: 'personnel_on_duty', label: 'Maintenance Teams Available', source: 'setting', fallback: 'Configure', tone: 'primary', link: '/department/settings' },
      { key: 'resolution_rate_pct', label: 'Power Supply Availability', source: 'stats', suffix: '%', tone: 'success' },
      { key: 'critical', label: 'Critical Electrical Faults', source: 'stats', tone: 'danger', pulse: true, link: '/department/complaints?severity=CRITICAL' },
    ],
    panels: [
      { title: 'Transformer Status', type: 'resource_status', resourceKey: 'operational_units', label: 'Operational Transformers' },
      { title: 'Substation Locations', type: 'facilities', emptyText: 'Configure substations in Settings or map incoming feeder reports.' },
      { title: 'Electrical Maintenance Work Orders', type: 'work_orders', emptyText: 'No active electrical work orders pending.' },
    ],
    activitiesTitle: 'Recent Power Supply Activities',
  },

  'Public Safety & Police': {
    department: 'Public Safety & Police',
    heroTitle: 'Public Safety & Police Operations',
    heroSubtitle:
      'Coordinate civic patrol dispatches, citizen emergency assistance, hazard cordons, and law enforcement updates.',
    mapTitle: 'Crime Hotspot Map',
    mapSubtitle: 'Live geocoded public safety alerts and patrol deployment zones',
    charts: {
      distributionTitle: 'Crime and Complaint Distribution',
      dailyTrendTitle: 'Daily Case Registration Trend',
      performanceTitle: 'Case Resolution Performance',
      analysisTitle: 'Crime Category Analysis',
    },
    kpis: [
      { key: 'total_workload', label: 'Active Public Safety Complaints', source: 'stats', tone: 'accent', link: '/department/complaints' },
      { key: 'today_count', label: 'Cases Registered Today', source: 'stats', tone: 'primary', link: '/department/complaints' },
      { key: 'resolved', label: 'Cases Resolved', source: 'stats', tone: 'success', link: '/department/all-complaints' },
      { key: 'personnel_on_duty', label: 'Officers on Duty', source: 'setting', fallback: 'Configure', tone: 'info', link: '/department/settings' },
      { key: 'vehicles_available', label: 'Patrol Vehicles Available', source: 'setting', fallback: 'Configure', tone: 'primary', link: '/department/settings' },
      { key: 'high_priority', label: 'Emergency Calls', source: 'stats', tone: 'warning', link: '/department/complaints' },
      { key: 'critical', label: 'Critical Cases', source: 'stats', tone: 'danger', pulse: true, link: '/department/complaints?severity=CRITICAL' },
    ],
    panels: [
      { title: 'Police Station Locations', type: 'facilities', emptyText: 'Add precinct/station zones in Settings.' },
      { title: 'Patrol Unit Status', type: 'resource_status', resourceKey: 'vehicles_available', label: 'Patrol Units Deployed' },
      { title: 'Public Safety Alerts', type: 'work_orders', emptyText: 'No open patrol dispatch work orders.' },
    ],
    activitiesTitle: 'Recent Police Activities',
  },

  'Roads & Infrastructure': {
    department: 'Roads & Infrastructure',
    heroTitle: 'Roads & Infrastructure Workstation',
    heroSubtitle:
      'Manage pothole remediation, asphalt resurfacing crews, drainage repairs, and civic construction tracking.',
    mapTitle: 'Road Damage Hotspot Map',
    mapSubtitle: 'Live geocoded pothole, carriageway damage, and infrastructure repair markers',
    charts: {
      distributionTitle: 'Road Complaint Distribution',
      dailyTrendTitle: 'Daily Repair Request Trend',
      performanceTitle: 'Project Completion Performance',
      analysisTitle: 'Ward-wise Infrastructure Analysis',
    },
    kpis: [
      { key: 'total_workload', label: 'Active Road Complaints', source: 'stats', tone: 'accent', link: '/department/complaints' },
      { key: 'today_count', label: 'New Repair Requests', source: 'stats', tone: 'primary', link: '/department/complaints' },
      { key: 'in_progress_work_orders', label: 'Projects In Progress', source: 'stats', tone: 'info', link: '/department/work-orders' },
      { key: 'resolved', label: 'Repairs Completed', source: 'stats', tone: 'success', link: '/department/all-complaints' },
      { key: 'personnel_on_duty', label: 'Maintenance Teams Available', source: 'setting', fallback: 'Configure', tone: 'primary', link: '/department/settings' },
      { key: 'operational_units', label: 'Infrastructure Projects', source: 'setting', fallback: 'Configure', tone: 'primary', link: '/department/settings' },
      { key: 'critical', label: 'Critical Road Issues', source: 'stats', tone: 'danger', pulse: true, link: '/department/complaints?severity=CRITICAL' },
    ],
    panels: [
      { title: 'Road Repair Locations', type: 'facilities', emptyText: 'Areas with incoming road repair complaints appear here.' },
      { title: 'Infrastructure Project Tracking', type: 'work_orders', emptyText: 'No active road reconstruction work orders.' },
      { title: 'Maintenance Work Orders', type: 'resource_status', resourceKey: 'personnel_on_duty', label: 'Road Crews Configured' },
    ],
    activitiesTitle: 'Recent Infrastructure Activities',
  },

  'Water Supply & Sewerage': {
    department: 'Water Supply & Sewerage',
    heroTitle: 'Water Supply & Sewerage Operations',
    heroSubtitle:
      'Track potable water main leaks, contamination alerts, supply restoration schedules, and sewer maintenance.',
    mapTitle: 'Water Leakage Hotspot Map',
    mapSubtitle: 'Live geocoded water main leaks, pressure faults, and sewerage choke locations',
    charts: {
      distributionTitle: 'Water and Sewerage Complaint Distribution',
      dailyTrendTitle: 'Daily Supply Request Trend',
      performanceTitle: 'Pipeline Maintenance Performance',
      analysisTitle: 'Sewerage Resolution Trend',
    },
    kpis: [
      { key: 'total_workload', label: 'Active Water Complaints', source: 'stats', tone: 'accent', link: '/department/complaints' },
      { key: 'today_count', label: 'Water Supply Requests', source: 'stats', tone: 'primary', link: '/department/complaints' },
      { key: 'resolved', label: 'Resolved Complaints', source: 'stats', tone: 'success', link: '/department/all-complaints' },
      { key: 'active_areas_count', label: 'Active Water Supply Zones', source: 'stats', tone: 'info' },
      { key: 'in_progress_work_orders', label: 'Pipeline Maintenance Tasks', source: 'stats', tone: 'primary', link: '/department/work-orders' },
      { key: 'assigned', label: 'Sewerage Complaints', source: 'stats', tone: 'warning', link: '/department/complaints' },
      { key: 'critical', label: 'Critical Leakage Alerts', source: 'stats', tone: 'danger', pulse: true, link: '/department/complaints?severity=CRITICAL' },
    ],
    panels: [
      { title: 'Water Tank Locations', type: 'facilities', emptyText: 'Add reservoir/overhead tank zones in Settings.' },
      { title: 'Pipeline Network Status', type: 'resource_status', resourceKey: 'operational_units', label: 'Active Supply Networks' },
      { title: 'Sewerage Blockage Locations', type: 'work_orders', emptyText: 'No active pipeline/sewerage work orders queued.' },
    ],
    activitiesTitle: 'Recent Department Activities',
  },

  'Public Health & Sanitation': {
    department: 'Public Health & Sanitation',
    heroTitle: 'Public Health & Sanitation Console',
    heroSubtitle:
      'Oversee street sanitation crews, waste collection routes, vector spraying, and civic public health alerts.',
    mapTitle: 'Public Health Hotspot Map',
    mapSubtitle: 'Live geocoded garbage accumulation, hygiene hazard, and sanitation service markers',
    charts: {
      distributionTitle: 'Public Health Complaint Distribution',
      dailyTrendTitle: 'Sanitation Request Trend',
      performanceTitle: 'Waste Collection Performance',
      analysisTitle: 'Health and Hygiene Complaint Analysis',
    },
    kpis: [
      { key: 'total_workload', label: 'Active Public Health Complaints', source: 'stats', tone: 'accent', link: '/department/complaints' },
      { key: 'today_count', label: 'Medical Requests Today', source: 'stats', tone: 'primary', link: '/department/complaints' },
      { key: 'in_progress_work_orders', label: 'Waste Collection Requests', source: 'stats', tone: 'info', link: '/department/work-orders' },
      { key: 'resolved', label: 'Resolved Complaints', source: 'stats', tone: 'success', link: '/department/all-complaints' },
      { key: 'personnel_on_duty', label: 'Medical Staff on Duty', source: 'setting', fallback: 'Configure', tone: 'primary', link: '/department/settings' },
      { key: 'vehicles_available', label: 'Sanitation Vehicles Available', source: 'setting', fallback: 'Configure', tone: 'primary', link: '/department/settings' },
      { key: 'critical', label: 'Critical Health Alerts', source: 'stats', tone: 'danger', pulse: true, link: '/department/complaints?severity=CRITICAL' },
    ],
    panels: [
      { title: 'Hospital and Clinic Locations', type: 'facilities', emptyText: 'Configure clinic/health centers in Settings.' },
      { title: 'Garbage Collection Hotspots', type: 'work_orders', emptyText: 'No open waste collection work orders pending.' },
      { title: 'Waste Collection Vehicle Status', type: 'resource_status', resourceKey: 'vehicles_available', label: 'Sanitation Fleet Available' },
    ],
    activitiesTitle: 'Recent Health and Sanitation Activities',
  },

  'Town Planning & Parks': {
    department: 'Town Planning & Parks',
    heroTitle: 'Town Planning & Urban Parks Console',
    heroSubtitle:
      'Review urban development permits, zoning violations, park maintenance tasks, and civic greening efforts.',
    mapTitle: 'Town Planning Map',
    mapSubtitle: 'Live geocoded zoning violations, encroachment alerts, and public park maintenance sites',
    charts: {
      distributionTitle: 'Building Application Distribution',
      dailyTrendTitle: 'Planning Approval Trend',
      performanceTitle: 'Development Project Performance',
      analysisTitle: 'Park Maintenance Analytics',
    },
    kpis: [
      { key: 'total_workload', label: 'Active Planning Applications', source: 'stats', tone: 'accent', link: '/department/complaints' },
      { key: 'today_count', label: 'Building Permission Requests', source: 'stats', tone: 'primary', link: '/department/complaints' },
      { key: 'assigned', label: 'Pending Approvals', source: 'stats', tone: 'warning', link: '/department/complaints' },
      { key: 'resolved', label: 'Approved Applications', source: 'stats', tone: 'success', link: '/department/all-complaints' },
      { key: 'in_progress_work_orders', label: 'Active Development Projects', source: 'stats', tone: 'info', link: '/department/work-orders' },
      { key: 'operational_units', label: 'Parks Under Maintenance', source: 'setting', fallback: 'Configure', tone: 'primary', link: '/department/settings' },
      { key: 'critical', label: 'Planning Violations', source: 'stats', tone: 'danger', pulse: true, link: '/department/complaints?severity=CRITICAL' },
    ],
    panels: [
      { title: 'Public Park Locations', type: 'facilities', emptyText: 'Add municipal parks/zones in Settings.' },
      { title: 'Park Maintenance Work Orders', type: 'work_orders', emptyText: 'No active park maintenance work orders.' },
      { title: 'Land Use and Zoning Information', type: 'resource_status', resourceKey: 'operational_units', label: 'Active Zoning & Park Units' },
    ],
    activitiesTitle: 'Recent Planning Activities',
  },
};

export function getDepartmentDashboardConfig(departmentName) {
  return (
    DEPARTMENT_DASHBOARD_CONFIGS[departmentName] ||
    DEPARTMENT_DASHBOARD_CONFIGS['Roads & Infrastructure']
  );
}
