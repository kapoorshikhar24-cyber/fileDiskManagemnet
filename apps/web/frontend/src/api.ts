import { Drive, FileItem, DuplicateGroup, FolderNode, Recommendation, DriveHealth } from './types';

const API_BASE = '/api/v1';

export function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
  const i = Math.floor(Math.log(Math.abs(bytes)) / Math.log(k));
  return `${(bytes / Math.pow(k, i)).toFixed(1)} ${sizes[i]}`;
}

export async function fetchDrives(): Promise<Drive[]> {
  const res = await fetch(`${API_BASE}/drives`);
  return res.json();
}

export async function startScan(targetPath: string, scanType: string = 'FULL'): Promise<{ scan_id: number }> {
  const res = await fetch(`${API_BASE}/scans`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ target_path: targetPath, scan_type: scanType }),
  });
  return res.json();
}

export async function cancelScan(scanId: number): Promise<void> {
  await fetch(`${API_BASE}/scans/${scanId}/cancel`, { method: 'POST' });
}

export async function fetchDashboard(driveId?: number) {
  const url = driveId ? `${API_BASE}/analytics?drive_id=${driveId}` : `${API_BASE}/analytics`;
  const res = await fetch(url);
  return res.json();
}

export async function fetchLargeFiles(tier: string = 'medium', limit: number = 50): Promise<{ items: FileItem[]; total: number }> {
  const res = await fetch(`${API_BASE}/files/large?tier=${tier}&limit=${limit}`);
  return res.json();
}

export async function fetchDuplicates(): Promise<DuplicateGroup[]> {
  const res = await fetch(`${API_BASE}/duplicates?limit=50`);
  return res.json();
}

export async function triggerDuplicateScan(): Promise<any> {
  const res = await fetch(`${API_BASE}/duplicates/scan`, { method: 'POST' });
  return res.json();
}

export async function fetchTopFolders(): Promise<FolderNode[]> {
  const res = await fetch(`${API_BASE}/folders/top?limit=25`);
  return res.json();
}

export async function fetchRecommendations(): Promise<Recommendation[]> {
  const res = await fetch(`${API_BASE}/recommendations`);
  return res.json();
}

export async function refreshRecommendations(): Promise<any> {
  const res = await fetch(`${API_BASE}/recommendations/refresh`, { method: 'POST' });
  return res.json();
}

export async function previewCleanup(filePaths: string[]) {
  const res = await fetch(`${API_BASE}/cleanup/preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ file_paths: filePaths }),
  });
  return res.json();
}

export async function approveCleanup(approvedItems: any[]) {
  const res = await fetch(`${API_BASE}/cleanup/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      approved_items: approvedItems,
      confirm_phrase: 'CONFIRM_CLEANUP',
    }),
  });
  return res.json();
}

export async function fetchHealth(): Promise<DriveHealth[]> {
  const res = await fetch(`${API_BASE}/health`);
  return res.json();
}

export async function fetchWatcherStatus(): Promise<{ running: boolean; watched_paths: string[]; events_processed: number }> {
  const res = await fetch(`${API_BASE}/watcher/status`);
  return res.json();
}

export async function triggerAutoUpdateRecords(driveId?: number, targetPath?: string): Promise<any> {
  const res = await fetch(`${API_BASE}/records/auto-update`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ drive_id: driveId, target_path: targetPath }),
  });
  return res.json();
}

export async function watchDirectory(path: string): Promise<any> {
  const res = await fetch(`${API_BASE}/watcher/watch`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path }),
  });
  return res.json();
}


