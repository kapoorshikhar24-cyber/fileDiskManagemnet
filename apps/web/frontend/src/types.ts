export interface Drive {
  id: number;
  letter: string;
  label: string;
  filesystem: string;
  drive_type: string;
  media_type: string;
  bus_type: string;
  model: string;
  total_bytes: number;
  used_bytes: number;
  free_bytes: number;
  is_accessible: boolean;
}

export interface CategoryStat {
  category: string;
  total_bytes: number;
  file_count: number;
}

export interface FileItem {
  id: number;
  filename: string;
  path: string;
  size_bytes: number;
  category: string;
  extension: string;
  modified_time: string | null;
  is_protected?: boolean;
}

export interface DuplicateGroup {
  id: number;
  sha256: string;
  size_bytes: number;
  file_count: number;
  wasted_bytes: number;
  category: string;
  items: Array<{
    id: number;
    path: string;
    is_suggested_original: boolean;
  }>;
}

export interface FolderNode {
  id?: number;
  folder_name: string;
  path: string;
  recursive_size_bytes: number;
  direct_size_bytes?: number;
  recursive_file_count?: number;
}

export interface Recommendation {
  id: number;
  name: string;
  path: string;
  size_bytes: number;
  type: string;
  risk_level: 'LOW' | 'MEDIUM' | 'HIGH';
  reason: string;
  suggested_action: string;
  last_modified: string | null;
}

export interface DriveHealth {
  device_id: string;
  friendly_name: string;
  health_status: string;
  operational_status: string;
  media_type: string;
  bus_type: string;
  smart_supported: boolean;
}

