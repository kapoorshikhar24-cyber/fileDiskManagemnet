import React from 'react';

interface LoaderProps {
  message?: string;
  size?: 'sm' | 'md' | 'lg';
}

export const Loader: React.FC<LoaderProps> = ({ message = 'Loading storage metrics...', size = 'md' }) => {
  const pixelSizes = { sm: 20, md: 36, lg: 50 };
  const s = pixelSizes[size];

  return (
    <div className="loading-container">
      <div
        className="fluent-spinner"
        style={{
          width: `${s}px`,
          height: `${s}px`,
          borderWidth: size === 'sm' ? '2px' : '3px',
        }}
      />
      {message && (
        <div style={{ fontSize: '13px', color: 'var(--text-muted)', fontWeight: 500 }}>
          {message}
        </div>
      )}
    </div>
  );
};

