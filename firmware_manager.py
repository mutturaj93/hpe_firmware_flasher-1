import os
import hashlib
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

class FirmwareManager:
    def __init__(self, firmware_dir='static/firmware'):
        self.firmware_dir = firmware_dir
        os.makedirs(firmware_dir, exist_ok=True)
    
    def list_firmware(self):
        """List available firmware files"""
        firmware_files = []
        
        for filename in os.listdir(self.firmware_dir):
            if filename.endswith('.fwpkg'):
                filepath = os.path.join(self.firmware_dir, filename)
                stat = os.stat(filepath)
                
                firmware_files.append({
                    'name': filename,
                    'size': stat.st_size,
                    'modified': datetime.fromtimestamp(stat.st_mtime).isoformat(),
                    'md5': self._calculate_md5(filepath)
                })
        
        return firmware_files
    
    def validate_firmware(self, filepath):
        """Validate firmware file"""
        if not os.path.exists(filepath):
            return False, "File does not exist"
        
        if not filepath.endswith('.fwpkg'):
            return False, "Invalid file extension. Must be .fwpkg"
        
        if os.path.getsize(filepath) == 0:
            return False, "File is empty"
        
        return True, "Valid firmware file"
    
    def _calculate_md5(self, filepath):
        """Calculate MD5 hash of file"""
        hash_md5 = hashlib.md5()
        with open(filepath, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)
        return hash_md5.hexdigest()
