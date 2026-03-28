import os
from datetime import timedelta

class Config:
    # Flask Configuration
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-secret-key-change-in-production'
    
    # File Upload Configuration
    UPLOAD_FOLDER = 'uploads'
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB max file size
    ALLOWED_EXTENSIONS = {'csv', 'xlsx'}
    
    # Firmware Configuration
    FIRMWARE_FOLDER = 'static/firmware'
    
    # Session Configuration
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30)
    
    # Redfish Configuration
    REDFISH_TIMEOUT = 30
    REDFISH_MAX_RETRIES = 3
    
    # Threading Configuration
    MAX_WORKERS = 10  # Maximum parallel server connections
    
    # Logging Configuration
    LOG_LEVEL = 'INFO'
    
    @staticmethod
    def init_app(app):
        pass
