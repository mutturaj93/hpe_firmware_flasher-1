import requests
import json
import logging
import time
from requests.auth import HTTPBasicAuth
from urllib3.exceptions import InsecureRequestWarning
import warnings

# Suppress SSL warnings
warnings.filterwarnings('ignore', category=InsecureRequestWarning)

logger = logging.getLogger(__name__)

class HPEServerClient:
    def __init__(self, ilo_ip, username, password, verify_ssl=False):
        self.ilo_ip = ilo_ip
        self.base_url = f"https://{ilo_ip}"
        self.username = username
        self.password = password
        self.verify_ssl = verify_ssl
        self.session = None
        self.auth = HTTPBasicAuth(username, password)
        
    def connect(self):
        """Connect to iLO Redfish API"""
        try:
            # Test connection
            response = requests.get(
                f"{self.base_url}/redfish/v1/",
                auth=self.auth,
                verify=self.verify_ssl,
                timeout=10
            )
            
            if response.status_code == 200:
                self.session = requests.Session()
                self.session.auth = self.auth
                self.session.verify = self.verify_ssl
                logger.info(f"Connected to iLO at {self.ilo_ip}")
                return True
            else:
                logger.error(f"Failed to connect to {self.ilo_ip}: {response.status_code}")
                return False
                
        except Exception as e:
            logger.error(f"Connection error to {self.ilo_ip}: {str(e)}")
            return False
    
    def upload_firmware(self, firmware_path):
        """Upload firmware file to iLO"""
        try:
            # Get firmware update service
            response = self.session.get(
                f"{self.base_url}/redfish/v1/UpdateService",
                timeout=30
            )
            
            if response.status_code != 200:
                return {'success': False, 'error': 'Failed to access UpdateService'}
            
            update_service = response.json()
            
            # Check for firmware upload endpoints
            if 'MultipartHttpPushUri' in update_service.get('Actions', {}).get('#UpdateService.SimpleUpdate', {}):
                upload_uri = update_service['Actions']['#UpdateService.SimpleUpdate']['MultipartHttpPushUri']
            elif 'HttpPushUri' in update_service:
                upload_uri = update_service['HttpPushUri']
            else:
                return {'success': False, 'error': 'No firmware upload endpoint found'}
            
            # Prepare firmware file
            with open(firmware_path, 'rb') as f:
                firmware_data = f.read()
            
            # Upload firmware
            headers = {
                'Content-Type': 'application/octet-stream',
                'OData-Version': '4.0'
            }
            
            response = self.session.post(
                f"{self.base_url}{upload_uri}",
                data=firmware_data,
                headers=headers,
                timeout=60
            )
            
            if response.status_code in [200, 202, 204]:
                logger.info(f"Firmware uploaded to {self.ilo_ip}")
                return {'success': True, 'message': 'Firmware uploaded successfully'}
            else:
                error_msg = f"Upload failed: {response.status_code} - {response.text}"
                logger.error(f"Failed to upload firmware to {self.ilo_ip}: {error_msg}")
                return {'success': False, 'error': error_msg}
                
        except Exception as e:
            error_msg = f"Upload error: {str(e)}"
            logger.error(f"Firmware upload error to {self.ilo_ip}: {error_msg}")
            return {'success': False, 'error': error_msg}
    
    def start_firmware_update(self):
        """Start firmware update process"""
        try:
            # Get update service
            response = self.session.get(
                f"{self.base_url}/redfish/v1/UpdateService",
                timeout=30
            )
            
            if response.status_code != 200:
                return {'success': False, 'error': 'Failed to access UpdateService'}
            
            update_service = response.json()
            
            # Check for simple update action
            if 'Actions' in update_service and '#UpdateService.SimpleUpdate' in update_service['Actions']:
                action_uri = update_service['Actions']['#UpdateService.SimpleUpdate']['target']
                
                # Prepare update request
                update_payload = {
                    "ImageURI": "",
                    "TransferProtocol": "HTTP",
                    "Targets": [],
                    "@Redfish.OperationApplyTime": "Immediate"
                }
                
                response = self.session.post(
                    f"{self.base_url}{action_uri}",
                    json=update_payload,
                    timeout=30
                )
                
                if response.status_code in [200, 202, 204]:
                    logger.info(f"Firmware update started on {self.ilo_ip}")
                    return {'success': True, 'message': 'Firmware update started'}
                else:
                    error_msg = f"Update start failed: {response.status_code} - {response.text}"
                    logger.error(f"Failed to start update on {self.ilo_ip}: {error_msg}")
                    return {'success': False, 'error': error_msg}
            else:
                return {'success': False, 'error': 'Simple update action not available'}
                
        except Exception as e:
            error_msg = f"Update error: {str(e)}"
            logger.error(f"Firmware update error on {self.ilo_ip}: {error_msg}")
            return {'success': False, 'error': error_msg}
    
    def get_update_status(self):
        """Get firmware update status"""
        try:
            response = self.session.get(
                f"{self.base_url}/redfish/v1/UpdateService",
                timeout=30
            )
            
            if response.status_code == 200:
                data = response.json()
                return {
                    'success': True,
                    'state': data.get('Oem', {}).get('Hpe', {}).get('State', 'Unknown'),
                    'percent_complete': data.get('Oem', {}).get('Hpe', {}).get('PercentComplete', 0)
                }
            else:
                return {'success': False, 'error': 'Failed to get update status'}
                
        except Exception as e:
            return {'success': False, 'error': str(e)}
    
    def disconnect(self):
        """Cleanup session"""
        if self.session:
            self.session.close()
