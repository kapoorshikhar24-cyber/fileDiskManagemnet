"""
Windows Drive Space Manager - Custom Exceptions
"""

class DriveManagerException(Exception):
    """Base exception for Windows Drive Space Manager."""
    pass


class DriveNotFoundError(DriveManagerException):
    """Raised when a specified drive or partition cannot be located."""
    pass


class ScanCancelledException(DriveManagerException):
    """Raised when an ongoing scan is cancelled by the user."""
    pass


class ProtectedFileException(DriveManagerException):
    """Raised when a cleanup action attempts to touch a protected Windows system file or folder."""
    pass


class StaleFileException(DriveManagerException):
    """Raised when a file's state (size, modified time, existence) has changed since it was indexed."""
    pass


class RecycleBinError(DriveManagerException):
    """Raised when moving a file to the Windows Recycle Bin fails."""
    pass


class SecurityViolationError(DriveManagerException):
    """Raised when an unauthorized or potentially dangerous file operation is detected."""
    pass

