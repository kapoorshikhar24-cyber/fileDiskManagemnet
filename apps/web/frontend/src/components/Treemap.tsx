import React from 'react';
import { FolderNode } from '../types';
import { formatBytes } from '../api';

const COLORS = [
  '#0078d4', '#107c41', '#d83b01', '#5c2d91',
  '#008272', '#8e562e', '#b146c2', '#038387', '#498205'
];

interface Props {
  folders: FolderNode[];
  onFolderClick?: (path: string) => void;
}

export const Treemap: React.FC<Props> = ({ folders, onFolderClick }) => {
  const total = folders.reduce((sum, f) => sum + (f.recursive_size_bytes || 0), 0);

  if (!folders.length || total === 0) {
    return (
      <div style={{ padding: '40px', textAlign: 'center', color: 'var(--text-muted)' }}>
        No scanned folder hierarchy data available. Run a scan to populate treemap.
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px', height: '360px', width: '100%', borderRadius: '8px', overflow: 'hidden' }}>
      {folders.map((f, i) => {
        const ratio = (f.recursive_size_bytes || 0) / total;
        const flexWidth = Math.max(12, Math.round(ratio * 100));
        const color = COLORS[i % COLORS.length];

        return (
          <div
            key={f.path}
            onClick={() => onFolderClick && onFolderClick(f.path)}
            title={`${f.path}\n${formatBytes(f.recursive_size_bytes)}`}
            style={{
              flex: `${flexWidth} 1 120px`,
              minHeight: '80px',
              backgroundColor: color,
              borderRadius: '6px',
              padding: '10px',
              color: '#ffffff',
              cursor: 'pointer',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'space-between',
              boxShadow: 'inset 0 0 0 1px rgba(0,0,0,0.2)',
              transition: 'transform 0.15s ease',
            }}
          >
            <div style={{ fontWeight: 600, fontSize: '13px', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {f.folder_name}
            </div>
            <div style={{ fontSize: '11px', opacity: 0.9 }}>
              {formatBytes(f.recursive_size_bytes)}
            </div>
          </div>
        );
      })}
    </div>
  );
};

