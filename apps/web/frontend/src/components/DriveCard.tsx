import React from 'react';
import { Drive } from '../types';
import { formatBytes } from '../api';
import { HardDrive } from 'lucide-react';

interface Props {
  drive: Drive;
  onScan: (letter: string) => void;
}

export const DriveCard: React.FC<Props> = ({ drive, onScan }) => {
  const total = Math.max(1, drive.total_bytes);
  const used = drive.used_bytes;
  const free = drive.free_bytes;
  const percent = Math.min(100, Math.round((used / total) * 100));

  const isCritical = percent > 85;

  return (
    <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <HardDrive size={22} color="var(--accent-blue)" />
          <div>
            <span style={{ fontWeight: 700, fontSize: '15px' }}>{drive.letter}</span>{' '}
            <span style={{ color: 'var(--text-muted)', fontSize: '13px' }}>{drive.label}</span>
          </div>
        </div>
        <span
          style={{
            fontSize: '11px',
            fontWeight: 600,
            padding: '2px 8px',
            borderRadius: '4px',
            backgroundColor: '#2b3b4c',
            color: '#60cdff',
          }}
        >
          {drive.media_type} • {drive.bus_type}
        </span>
      </div>

      <div className="progress-bar-container">
        <div
          className="progress-bar-fill"
          style={{
            width: `${percent}%`,
            backgroundColor: isCritical ? 'var(--accent-red)' : '#60cdff',
          }}
        />
      </div>

      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
          <b style={{ color: '#ffffff' }}>{formatBytes(free)}</b> free of {formatBytes(total)} ({percent}% used)
        </div>
        <button className="btn btn-primary" onClick={() => onScan(drive.letter)}>
          Scan
        </button>
      </div>
    </div>
  );
};

