import React from 'react';
import { formatBytes } from '../api';
import { AlertTriangle, Trash2, X } from 'lucide-react';

interface Props {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: () => void;
  items: Array<{ path: string; size_bytes?: number }>;
}

export const CleanupModal: React.FC<Props> = ({ isOpen, onClose, onConfirm, items }) => {
  if (!isOpen) return null;

  const totalBytes = items.reduce((sum, i) => sum + (i.size_bytes || 0), 0);

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        backgroundColor: 'rgba(0,0,0,0.7)',
        backdropFilter: 'blur(4px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        zIndex: 1000,
      }}
    >
      <div
        className="card"
        style={{
          width: '640px',
          maxWidth: '90vw',
          maxHeight: '80vh',
          display: 'flex',
          flexDirection: 'column',
          gap: '14px',
          backgroundColor: '#1c1c24',
          borderColor: '#3a3a48',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#ff8b8b', fontWeight: 700, fontSize: '16px' }}>
            <AlertTriangle size={20} />
            Confirm Recycle Bin Cleanup
          </div>
          <button onClick={onClose} style={{ background: 'transparent', border: 'none', color: '#a0a0ab', cursor: 'pointer' }}>
            <X size={20} />
          </button>
        </div>

        <div style={{ backgroundColor: '#331d20', border: '1px solid #6b262a', padding: '12px', borderRadius: '6px', fontSize: '13px', color: '#e0d0d0' }}>
          Selected files will be moved safely to the <b>Windows Recycle Bin</b>.<br />
          System protected directories (e.g. Windows, Program Files, System Volume Information) are locked and protected.
        </div>

        <div style={{ fontSize: '14px', color: '#60cdff', fontWeight: 600 }}>
          {items.length} items selected • {formatBytes(totalBytes)} recoverable storage
        </div>

        <div style={{ maxHeight: '240px', overflowY: 'auto', border: '1px solid var(--border-subtle)', borderRadius: '6px' }}>
          <table>
            <thead>
              <tr>
                <th>Target Path</th>
                <th style={{ width: '100px' }}>Size</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it, idx) => (
                <tr key={idx}>
                  <td style={{ wordBreak: 'break-all' }}>{it.path}</td>
                  <td>{formatBytes(it.size_bytes || 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', marginTop: '10px' }}>
          <button className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-danger" onClick={onConfirm}>
            <Trash2 size={16} /> Send to Windows Recycle Bin
          </button>
        </div>
      </div>
    </div>
  );
};

