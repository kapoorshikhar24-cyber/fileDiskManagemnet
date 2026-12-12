import React, { useState, useEffect } from 'react';
import {
  LayoutDashboard, HardDrive, FolderTree, FileSearch,
  Copy, Sparkles, HeartPulse, Trash2, RefreshCw, XCircle, Loader2
} from 'lucide-react';
import {
  Drive, FileItem, DuplicateGroup, FolderNode, Recommendation, DriveHealth,
} from './types';
import {
  fetchDrives, fetchDashboard, fetchLargeFiles, fetchDuplicates,
  triggerDuplicateScan, fetchTopFolders, fetchRecommendations,
  refreshRecommendations, approveCleanup, fetchHealth,
  startScan, cancelScan, formatBytes, triggerAutoUpdateRecords
} from './api';
import { DriveCard } from './components/DriveCard';
import { Treemap } from './components/Treemap';
import { CleanupModal } from './components/CleanupModal';
import { Loader } from './components/Loader';

type NavTab = 'dashboard' | 'drives' | 'folders' | 'large_files' | 'duplicates' | 'cleanup' | 'health';

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<NavTab>('dashboard');
  const [drives, setDrives] = useState<Drive[]>([]);
  const [selectedTarget, setSelectedTarget] = useState<string>('C:\\');

  // Loading states
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [loadingMessage, setLoadingMessage] = useState<string>('Loading dashboard metrics...');
  const [isScanningDuplicates, setIsScanningDuplicates] = useState<boolean>(false);
  const [isRefreshingRecs, setIsRefreshingRecs] = useState<boolean>(false);
  const [isRefreshingDrives, setIsRefreshingDrives] = useState<boolean>(false);
  const [isAutoUpdating, setIsAutoUpdating] = useState<boolean>(false);

  // Scan state
  const [activeScanId, setActiveScanId] = useState<number | null>(null);
  const [scanProgress, setScanProgress] = useState<{
    percent: number;
    files: number;
    bytes: number;
    folder: string;
    status: string;
  }>({ percent: 0, files: 0, bytes: 0, folder: '', status: 'IDLE' });

  // Data states
  const [dashboardData, setDashboardData] = useState<any>(null);
  const [largeFiles, setLargeFiles] = useState<FileItem[]>([]);
  const [selectedLargeFiles, setSelectedLargeFiles] = useState<Set<number>>(new Set());
  const [duplicates, setDuplicates] = useState<DuplicateGroup[]>([]);
  const [folders, setFolders] = useState<FolderNode[]>([]);
  const [recommendations, setRecommendations] = useState<Recommendation[]>([]);
  const [selectedRecs, setSelectedRecs] = useState<Set<number>>(new Set());
  const [healthData, setHealthData] = useState<DriveHealth[]>([]);

  // Cleanup modal
  const [modalOpen, setModalOpen] = useState(false);
  const [modalItems, setModalItems] = useState<Array<{ path: string; size_bytes?: number }>>([]);

  // Server-Sent Events for Live Scanning
  useEffect(() => {
    if (!activeScanId) return;

    const eventSource = new EventSource(`/api/v1/scans/${activeScanId}/events`);
    eventSource.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        setScanProgress({
          percent: data.percent || 0,
          files: data.files || 0,
          bytes: data.bytes || 0,
          folder: data.folder || '',
          status: data.status || 'RUNNING',
        });
        if (data.status === 'COMPLETED' || data.status === 'CANCELLED' || data.status === 'FAILED') {
          eventSource.close();
          setActiveScanId(null);
          loadDashboard(false);
          loadDrives(false);
          if (activeTab === 'large_files') loadLargeFiles('medium', false);
          if (activeTab === 'folders') loadFolders(false);
        }
      } catch (err) {
        // format error
      }
    };

    eventSource.onerror = () => {
      eventSource.close();
      setActiveScanId(null);
    };

    return () => {
      eventSource.close();
    };
  }, [activeScanId, activeTab]);

  // Loaders with loading states
  async function loadDrives(showLoader = true) {
    if (showLoader) {
      setIsLoading(true);
      setLoadingMessage('Discovering connected storage drives...');
    }
    try {
      const data = await fetchDrives();
      setDrives(data);
      if (data.length > 0 && !selectedTarget) {
        setSelectedTarget(data[0].letter + '\\');
      }
    } finally {
      if (showLoader) setIsLoading(false);
    }
  }

  async function loadDashboard(showLoader = true) {
    if (showLoader) {
      setIsLoading(true);
      setLoadingMessage('Aggregating storage distribution metrics...');
    }
    try {
      const [dash, drvs] = await Promise.all([fetchDashboard(), fetchDrives()]);
      setDashboardData(dash);
      setDrives(drvs);
      if (drvs.length > 0 && !selectedTarget) {
        setSelectedTarget(drvs[0].letter + '\\');
      }
    } finally {
      if (showLoader) setIsLoading(false);
    }
  }

  async function loadLargeFiles(tier: string = 'medium', showLoader = true) {
    if (showLoader) {
      setIsLoading(true);
      setLoadingMessage(`Scanning for large files (${tier})...`);
    }
    try {
      const res = await fetchLargeFiles(tier);
      setLargeFiles(res.items || []);
    } finally {
      if (showLoader) setIsLoading(false);
    }
  }

  async function loadDuplicates(showLoader = true) {
    if (showLoader) {
      setIsLoading(true);
      setLoadingMessage('Loading duplicate file groups...');
    }
    try {
      const data = await fetchDuplicates();
      setDuplicates(data);
    } finally {
      if (showLoader) setIsLoading(false);
    }
  }

  async function loadFolders(showLoader = true) {
    if (showLoader) {
      setIsLoading(true);
      setLoadingMessage('Calculating folder hierarchy and treemap...');
    }
    try {
      const data = await fetchTopFolders();
      setFolders(data);
    } finally {
      if (showLoader) setIsLoading(false);
    }
  }

  async function loadRecommendations(showLoader = true) {
    if (showLoader) {
      setIsLoading(true);
      setLoadingMessage('Evaluating cleanup candidates & risk levels...');
    }
    try {
      const data = await fetchRecommendations();
      setRecommendations(data);
    } finally {
      if (showLoader) setIsLoading(false);
    }
  }

  async function loadHealth(showLoader = true) {
    if (showLoader) {
      setIsLoading(true);
      setLoadingMessage('Querying disk hardware & SMART telemetry...');
    }
    try {
      const data = await fetchHealth();
      setHealthData(data);
    } finally {
      if (showLoader) setIsLoading(false);
    }
  }

  // Tab switch effect
  useEffect(() => {
    if (activeTab === 'dashboard') loadDashboard();
    else if (activeTab === 'drives') loadDrives();
    else if (activeTab === 'folders') loadFolders();
    else if (activeTab === 'large_files') loadLargeFiles();
    else if (activeTab === 'duplicates') loadDuplicates();
    else if (activeTab === 'cleanup') loadRecommendations();
    else if (activeTab === 'health') loadHealth();
  }, [activeTab]);

  // Scan Handlers
  async function handleStartScan(target?: string) {
    const p = target || selectedTarget;
    const res = await startScan(p);
    setActiveScanId(res.scan_id);
    setScanProgress({ percent: 0, files: 0, bytes: 0, folder: p, status: 'RUNNING' });
  }

  async function handleCancelScan() {
    if (activeScanId) {
      await cancelScan(activeScanId);
      setActiveScanId(null);
      setScanProgress((prev) => ({ ...prev, status: 'CANCELLED' }));
    }
  }

  // Actions
  async function handleRefreshDrives() {
    setIsRefreshingDrives(true);
    try {
      await loadDrives(false);
    } finally {
      setIsRefreshingDrives(false);
    }
  }

  async function handleTriggerDuplicateScan() {
    setIsScanningDuplicates(true);
    try {
      const res = await triggerDuplicateScan();
      alert(`Duplicate Analysis Complete: Found ${res.duplicate_groups_found} duplicate groups.`);
      await loadDuplicates(false);
    } finally {
      setIsScanningDuplicates(false);
    }
  }

  async function handleRefreshRecommendations() {
    setIsRefreshingRecs(true);
    try {
      const res = await refreshRecommendations();
      alert(`Recommendations Refreshed: Generated ${res.total_recommendations} suggestions.`);
      await loadRecommendations(false);
    } finally {
      setIsRefreshingRecs(false);
    }
  }

  async function handleAutoUpdateRecords() {
    setIsAutoUpdating(true);
    try {
      const res = await triggerAutoUpdateRecords();
      alert(`Records Auto-Updated:\n• Verified: ${res.stats?.verified_files || 0}\n• Updated: ${res.stats?.modified_updated || 0}\n• Marked Deleted: ${res.stats?.deleted_marked || 0}`);
      await Promise.all([loadDashboard(false), loadDrives(false)]);
    } catch (e: any) {
      alert(`Auto-update error: ${e.message}`);
    } finally {
      setIsAutoUpdating(false);
    }
  }

  // Cleanup Execution Handlers
  function openCleanupForRecs() {
    const items = recommendations
      .filter((r) => selectedRecs.has(r.id))
      .map((r) => ({ path: r.path, size_bytes: r.size_bytes }));
    if (!items.length) {
      alert('Please select at least one item from the table to review.');
      return;
    }
    setModalItems(items);
    setModalOpen(true);
  }

  function openCleanupForLargeFiles() {
    const items = largeFiles
      .filter((f) => selectedLargeFiles.has(f.id))
      .map((f) => ({ path: f.path, size_bytes: f.size_bytes }));
    if (!items.length) {
      alert('Please select files in the table to review.');
      return;
    }
    setModalItems(items);
    setModalOpen(true);
  }

  async function handleConfirmCleanup() {
    setModalOpen(false);
    setIsLoading(true);
    setLoadingMessage('Moving approved files to Windows Recycle Bin...');
    try {
      const res = await approveCleanup(modalItems);
      alert(`Recycle Bin Success: Cleaned ${res.success_count} files (${formatBytes(res.freed_bytes)} freed).`);
      setSelectedRecs(new Set());
      setSelectedLargeFiles(new Set());
      await Promise.all([loadRecommendations(false), loadDashboard(false), loadLargeFiles('medium', false)]);
    } catch (e: any) {
      alert(`Cleanup error: ${e.message}`);
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <div className="app-container">
      {/* Sidebar */}
      <div className="sidebar">
        <div className="brand">
          <HardDrive className="brand-icon" />
          <div>
            <div className="brand-title">Drive Space Manager</div>
            <div className="brand-subtitle">Windows Storage Platform</div>
          </div>
        </div>

        <nav className="nav-list">
          <button
            className={`nav-btn ${activeTab === 'dashboard' ? 'active' : ''}`}
            onClick={() => setActiveTab('dashboard')}
          >
            <LayoutDashboard size={18} /> Dashboard
          </button>
          <button
            className={`nav-btn ${activeTab === 'drives' ? 'active' : ''}`}
            onClick={() => setActiveTab('drives')}
          >
            <HardDrive size={18} /> My Drives
          </button>
          <button
            className={`nav-btn ${activeTab === 'folders' ? 'active' : ''}`}
            onClick={() => setActiveTab('folders')}
          >
            <FolderTree size={18} /> Folder Analyzer
          </button>
          <button
            className={`nav-btn ${activeTab === 'large_files' ? 'active' : ''}`}
            onClick={() => setActiveTab('large_files')}
          >
            <FileSearch size={18} /> Large Files
          </button>
          <button
            className={`nav-btn ${activeTab === 'duplicates' ? 'active' : ''}`}
            onClick={() => setActiveTab('duplicates')}
          >
            <Copy size={18} /> Duplicate Finder
          </button>
          <button
            className={`nav-btn ${activeTab === 'cleanup' ? 'active' : ''}`}
            onClick={() => setActiveTab('cleanup')}
          >
            <Sparkles size={18} /> Cleanup Center
          </button>
          <button
            className={`nav-btn ${activeTab === 'health' ? 'active' : ''}`}
            onClick={() => setActiveTab('health')}
          >
            <HeartPulse size={18} /> Drive Health
          </button>
        </nav>

        <div style={{ fontSize: '11px', color: '#6e6e78', marginTop: 'auto', padding: '10px' }}>
          Localhost Mode • Windows Recycle Bin Safe
        </div>
      </div>

      {/* Main Content Area */}
      <div className="content-wrapper">
        {/* Top Scan Header */}
        <div className="top-scan-bar">
          <div className="scan-controls">
            <span style={{ fontSize: '13px', fontWeight: 600 }}>Target:</span>
            <select
              className="target-select"
              value={selectedTarget}
              onChange={(e) => setSelectedTarget(e.target.value)}
              disabled={activeScanId !== null}
            >
              {drives.map((d) => (
                <option key={d.letter} value={d.letter + '\\'}>
                  {d.letter} ({d.drive_type})
                </option>
              ))}
            </select>

            <button
              className="btn btn-primary"
              onClick={() => handleStartScan()}
              disabled={activeScanId !== null}
            >
              Start Scan
            </button>

            {activeScanId !== null && (
              <button className="btn btn-danger" onClick={handleCancelScan}>
                <XCircle size={16} /> Cancel
              </button>
            )}

            <button
              className="btn btn-secondary"
              onClick={handleAutoUpdateRecords}
              disabled={isAutoUpdating || activeScanId !== null}
              title="Reconcile database records with actual disk files"
              style={{ display: 'flex', alignItems: 'center', gap: '6px' }}
            >
              <RefreshCw size={14} className={isAutoUpdating ? 'spinner' : ''} />
              Auto-Update Records
            </button>

            <div style={{ marginLeft: 'auto', fontSize: '12px', color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: '10px' }}>
              <span style={{ fontSize: '11px', color: '#60cdff', background: 'rgba(96, 205, 255, 0.1)', padding: '3px 8px', borderRadius: '4px', border: '1px solid rgba(96, 205, 255, 0.2)' }}>
                🟢 Auto-Update: Active
              </span>
              {activeScanId !== null ? (
                <>
                  <Loader2 size={14} className="spinner" color="#60cdff" />
                  <span>
                    {scanProgress.files.toLocaleString()} files ({formatBytes(scanProgress.bytes)}) •{' '}
                    <span style={{ color: '#60cdff' }}>{scanProgress.folder.slice(-30)}</span>
                  </span>
                </>
              ) : (
                'Scanner Idle'
              )}
            </div>
          </div>

          <div className="progress-bar-container">
            <div
              className="progress-bar-fill"
              style={{ width: `${scanProgress.percent}%` }}
            />
          </div>
        </div>

        {/* Content Body with Integrated Loader */}
        {isLoading ? (
          <Loader message={loadingMessage} size="md" />
        ) : (
          <>
            {/* 1. Dashboard Tab */}
            {activeTab === 'dashboard' && dashboardData && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                <div className="grid-3">
                  <div className="card">
                    <div className="card-title">Total Storage</div>
                    <div className="card-value" style={{ color: '#60cdff' }}>
                      {formatBytes(dashboardData.total_storage_bytes || 0)}
                    </div>
                  </div>
                  <div className="card">
                    <div className="card-title">Available Free Space</div>
                    <div className="card-value" style={{ color: '#4cdb83' }}>
                      {formatBytes(dashboardData.free_storage_bytes || 0)}
                    </div>
                  </div>
                  <div className="card">
                    <div className="card-title">Duplicate Waste</div>
                    <div className="card-value" style={{ color: '#ffaa7a' }}>
                      {formatBytes(dashboardData.duplicate_stats?.total_wasted_bytes || 0)}
                    </div>
                  </div>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
                  <div className="card">
                    <div style={{ fontWeight: 600, marginBottom: '12px' }}>Storage by File Category</div>
                    <div className="table-container">
                      <table>
                        <thead>
                          <tr>
                            <th>Category</th>
                            <th>Size</th>
                            <th>Files</th>
                          </tr>
                        </thead>
                        <tbody>
                          {dashboardData.category_distribution?.map((c: any) => (
                            <tr key={c.category}>
                              <td>{c.category}</td>
                              <td>{formatBytes(c.total_bytes)}</td>
                              <td>{c.file_count.toLocaleString()}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  <div className="card">
                    <div style={{ fontWeight: 600, marginBottom: '12px' }}>Largest Files Detected</div>
                    <div className="table-container">
                      <table>
                        <thead>
                          <tr>
                            <th>Filename</th>
                            <th>Category</th>
                            <th>Size</th>
                          </tr>
                        </thead>
                        <tbody>
                          {dashboardData.largest_files?.map((f: any, idx: number) => (
                            <tr key={idx}>
                              <td style={{ maxWidth: '180px', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                                {f.filename}
                              </td>
                              <td>{f.category}</td>
                              <td>{formatBytes(f.size_bytes)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* 2. My Drives Tab */}
            {activeTab === 'drives' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <h3>Connected Drives ({drives.length})</h3>
                  <button
                    className="btn btn-secondary"
                    onClick={handleRefreshDrives}
                    disabled={isRefreshingDrives}
                  >
                    <RefreshCw size={14} className={isRefreshingDrives ? 'spinner' : ''} />
                    {isRefreshingDrives ? 'Refreshing...' : 'Refresh Drives'}
                  </button>
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                  {drives.map((d) => (
                    <DriveCard key={d.letter} drive={d} onScan={(letter) => handleStartScan(letter + '\\')} />
                  ))}
                </div>
              </div>
            )}

            {/* 3. Folder Analyzer & Treemap */}
            {activeTab === 'folders' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                <div className="card">
                  <div style={{ fontWeight: 600, marginBottom: '12px' }}>Interactive Folder Treemap</div>
                  <Treemap folders={folders} />
                </div>

                <div className="card">
                  <div style={{ fontWeight: 600, marginBottom: '12px' }}>Largest Storage Folders</div>
                  <div className="table-container">
                    <table>
                      <thead>
                        <tr>
                          <th>Folder Name</th>
                          <th>Path</th>
                          <th>Recursive Size</th>
                          <th>Files</th>
                        </tr>
                      </thead>
                      <tbody>
                        {folders.map((f, idx) => (
                          <tr key={idx}>
                            <td style={{ fontWeight: 600 }}>{f.folder_name}</td>
                            <td style={{ color: 'var(--text-muted)' }}>{f.path}</td>
                            <td>{formatBytes(f.recursive_size_bytes)}</td>
                            <td>{f.recursive_file_count?.toLocaleString()}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            )}

            {/* 4. Large Files Finder */}
            {activeTab === 'large_files' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <button className="btn btn-secondary" onClick={() => loadLargeFiles('very_large')}>
                      Very Large (&gt;5GB)
                    </button>
                    <button className="btn btn-secondary" onClick={() => loadLargeFiles('large')}>
                      Large (&gt;1GB)
                    </button>
                    <button className="btn btn-secondary" onClick={() => loadLargeFiles('medium')}>
                      Medium (&gt;500MB)
                    </button>
                  </div>

                  <button className="btn btn-primary" onClick={openCleanupForLargeFiles}>
                    <Trash2 size={16} /> Review Selected for Recycle
                  </button>
                </div>

                <div className="table-container">
                  <table>
                    <thead>
                      <tr>
                        <th style={{ width: '40px' }}>Select</th>
                        <th>Filename</th>
                        <th>Size</th>
                        <th>Category</th>
                        <th>Path</th>
                      </tr>
                    </thead>
                    <tbody>
                      {largeFiles.map((f) => {
                        const isChecked = selectedLargeFiles.has(f.id);
                        return (
                          <tr key={f.id}>
                            <td>
                              <input
                                type="checkbox"
                                checked={isChecked}
                                onChange={(e) => {
                                  const next = new Set(selectedLargeFiles);
                                  if (e.target.checked) next.add(f.id);
                                  else next.delete(f.id);
                                  setSelectedLargeFiles(next);
                                }}
                              />
                            </td>
                            <td style={{ fontWeight: 600 }}>{f.filename}</td>
                            <td>{formatBytes(f.size_bytes)}</td>
                            <td>{f.category}</td>
                            <td style={{ color: 'var(--text-muted)', fontSize: '12px' }}>{f.path}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* 5. Duplicate Finder */}
            {activeTab === 'duplicates' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <button
                    className="btn btn-primary"
                    onClick={handleTriggerDuplicateScan}
                    disabled={isScanningDuplicates}
                  >
                    {isScanningDuplicates ? (
                      <>
                        <Loader2 size={14} className="spinner" /> Analyzing Duplicate Hashes...
                      </>
                    ) : (
                      'Scan Candidate Duplicates'
                    )}
                  </button>
                  <span style={{ color: '#60cdff', fontWeight: 600 }}>
                    {duplicates.length} duplicate groups discovered
                  </span>
                </div>

                <div className="table-container">
                  <table>
                    <thead>
                      <tr>
                        <th>SHA-256 Fingerprint</th>
                        <th>Size Each</th>
                        <th>Copies</th>
                        <th>Wasted Storage</th>
                      </tr>
                    </thead>
                    <tbody>
                      {duplicates.map((d) => (
                        <tr key={d.id}>
                          <td style={{ fontFamily: 'monospace' }}>{d.sha256.slice(0, 16)}...</td>
                          <td>{formatBytes(d.size_bytes)}</td>
                          <td>{d.file_count} copies</td>
                          <td style={{ color: '#ffaa7a', fontWeight: 600 }}>{formatBytes(d.wasted_bytes)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* 6. Cleanup Center */}
            {activeTab === 'cleanup' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <button
                    className="btn btn-secondary"
                    onClick={handleRefreshRecommendations}
                    disabled={isRefreshingRecs}
                  >
                    {isRefreshingRecs ? (
                      <>
                        <Loader2 size={14} className="spinner" /> Generating Recommendations...
                      </>
                    ) : (
                      <>
                        <Sparkles size={16} /> Refresh Recommendations
                      </>
                    )}
                  </button>

                  <button className="btn btn-danger" onClick={openCleanupForRecs}>
                    <Trash2 size={16} /> Send Selected to Recycle Bin
                  </button>
                </div>

                <div className="table-container">
                  <table>
                    <thead>
                      <tr>
                        <th style={{ width: '40px' }}>Select</th>
                        <th>Name</th>
                        <th>Risk Level</th>
                        <th>Type</th>
                        <th>Size</th>
                        <th>Reason</th>
                      </tr>
                    </thead>
                    <tbody>
                      {recommendations.map((r) => {
                        const isChecked = selectedRecs.has(r.id);
                        return (
                          <tr key={r.id}>
                            <td>
                              <input
                                type="checkbox"
                                checked={isChecked}
                                onChange={(e) => {
                                  const next = new Set(selectedRecs);
                                  if (e.target.checked) next.add(r.id);
                                  else next.delete(r.id);
                                  setSelectedRecs(next);
                                }}
                              />
                            </td>
                            <td style={{ fontWeight: 600 }}>{r.name}</td>
                            <td>
                              <span className={`badge badge-${r.risk_level.toLowerCase()}`}>
                                {r.risk_level}
                              </span>
                            </td>
                            <td>{r.type}</td>
                            <td>{formatBytes(r.size_bytes)}</td>
                            <td style={{ color: 'var(--text-muted)' }}>{r.reason}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* 7. Drive Health */}
            {activeTab === 'health' && (
              <div className="card">
                <div style={{ fontWeight: 600, marginBottom: '14px' }}>Hardware Health & SMART Telemetry</div>
                <div className="table-container">
                  <table>
                    <thead>
                      <tr>
                        <th>Device ID</th>
                        <th>Model / Friendly Name</th>
                        <th>Health Status</th>
                        <th>Media Type</th>
                        <th>Bus Interface</th>
                      </tr>
                    </thead>
                    <tbody>
                      {healthData.map((h, idx) => (
                        <tr key={idx}>
                          <td>{h.device_id}</td>
                          <td style={{ fontWeight: 600 }}>{h.friendly_name}</td>
                          <td>
                            <span className="badge badge-low">{h.health_status}</span>
                          </td>
                          <td>{h.media_type}</td>
                          <td>{h.bus_type}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {/* Manual Approval Cleanup Modal */}
      <CleanupModal
        isOpen={modalOpen}
        onClose={() => setModalOpen(false)}
        onConfirm={handleConfirmCleanup}
        items={modalItems}
      />
    </div>
  );
};
