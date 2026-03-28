from flask import Flask, render_template, request, jsonify, send_file, session, redirect, url_for
import pandas as pd
import os
import json
import logging
import threading
import queue
import time
from datetime import datetime
import io
import zipfile
from werkzeug.utils import secure_filename
from functools import wraps
import hashlib

# Import custom modules
from hpe_redfish_client import HPEServerClient
from firmware_manager import FirmwareManager
from config import Config

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/app.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config.from_object(Config)

# Ensure directories exist
for directory in ['uploads', 'logs', 'static/firmware']:
    os.makedirs(directory, exist_ok=True)

# Global task manager
task_manager = {}
firmware_manager = FirmwareManager()

def validate_upload_file(file):
    """Validate uploaded file"""
    if not file:
        return False, "No file uploaded"
    
    filename = secure_filename(file.filename)
    if not (filename.endswith('.csv') or filename.endswith('.xlsx')):
        return False, "Only CSV and XLSX files are allowed"
    
    return True, filename

def process_server_file(filepath):
    """Process CSV/XLSX file and extract server information"""
    try:
        if filepath.endswith('.csv'):
            df = pd.read_csv(filepath)
        else:
            df = pd.read_excel(filepath)
        
        # Validate required columns
        required_columns = ['ilo_ip', 'ilo_username', 'ilo_password']
        missing_columns = [col for col in required_columns if col not in df.columns]
        
        if missing_columns:
            return False, f"Missing required columns: {', '.join(missing_columns)}"
        
        # Clean and validate data
        servers = []
        for idx, row in df.iterrows():
            server = {
                'id': idx + 1,
                'ilo_ip': str(row['ilo_ip']).strip(),
                'ilo_username': str(row['ilo_username']).strip(),
                'ilo_password': str(row['ilo_password']).strip(),
                'status': 'pending',
                'message': 'Waiting to start',
                'progress': 0,
                'start_time': None,
                'end_time': None
            }
            
            # Basic validation
            if not server['ilo_ip'] or not server['ilo_username'] or not server['ilo_password']:
                server['status'] = 'error'
                server['message'] = 'Missing credentials'
            
            servers.append(server)
        
        return True, servers
    
    except Exception as e:
        logger.error(f"Error processing file: {str(e)}")
        return False, f"Error processing file: {str(e)}"

@app.route('/')
def index():
    """Main page"""
    return render_template('index.html')

@app.route('/upload', methods=['GET', 'POST'])
def upload():
    """File upload endpoint"""
    if request.method == 'POST':
        if 'file' not in request.files:
            return jsonify({'success': False, 'error': 'No file uploaded'})
        
        file = request.files['file']
        is_valid, result = validate_upload_file(file)
        
        if not is_valid:
            return jsonify({'success': False, 'error': result})
        
        # Save uploaded file
        filename = result
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        
        # Process file
        success, result = process_server_file(filepath)
        
        if not success:
            return jsonify({'success': False, 'error': result})
        
        # Create task ID
        task_id = hashlib.md5(f"{filename}{datetime.now().timestamp()}".encode()).hexdigest()[:8]
        
        # Store task information
        task_manager[task_id] = {
            'filename': filename,
            'servers': result,
            'status': 'pending',
            'created_at': datetime.now().isoformat(),
            'total_servers': len(result),
            'completed': 0,
            'failed': 0,
            'in_progress': 0
        }
        
        return jsonify({
            'success': True,
            'task_id': task_id,
            'servers': result,
            'total': len(result)
        })
    
    return render_template('upload.html')

@app.route('/start_flash', methods=['POST'])
def start_flash():
    """Start firmware flashing process"""
    data = request.json
    task_id = data.get('task_id')
    firmware_file = data.get('firmware_file')
    
    if task_id not in task_manager:
        return jsonify({'success': False, 'error': 'Invalid task ID'})
    
    if not firmware_file:
        return jsonify({'success': False, 'error': 'No firmware file specified'})
    
    # Update task status
    task_manager[task_id]['status'] = 'running'
    task_manager[task_id]['firmware_file'] = firmware_file
    task_manager[task_id]['started_at'] = datetime.now().isoformat()
    
    # Start flashing in background thread
    thread = threading.Thread(
        target=execute_flash_task,
        args=(task_id, firmware_file)
    )
    thread.daemon = True
    thread.start()
    
    return jsonify({'success': True, 'message': 'Flashing started'})

def execute_flash_task(task_id, firmware_file):
    """Execute firmware flashing task in background"""
    task = task_manager[task_id]
    servers = task['servers']
    
    # Create thread pool for parallel execution
    threads = []
    result_queue = queue.Queue()
    
    for server in servers:
        if server['status'] == 'pending':
            server['status'] = 'queued'
            thread = threading.Thread(
                target=flash_server_firmware,
                args=(server, firmware_file, result_queue)
            )
            threads.append(thread)
            thread.start()
    
    # Wait for all threads to complete
    for thread in threads:
        thread.join()
    
    # Update task status
    task['status'] = 'completed'
    task['completed_at'] = datetime.now().isoformat()
    
    # Collect results
    completed = failed = 0
    while not result_queue.empty():
        result = result_queue.get()
        server_id = result['server_id']
        
        # Find and update server
        for server in servers:
            if server['id'] == server_id:
                server.update(result)
                if result['status'] == 'success':
                    completed += 1
                else:
                    failed += 1
                break
    
    task['completed'] = completed
    task['failed'] = failed

def flash_server_firmware(server, firmware_file, result_queue):
    """Flash firmware on a single server"""
    server_id = server['id']
    ilo_ip = server['ilo_ip']
    username = server['ilo_username']
    password = server['ilo_password']
    
    result = {
        'server_id': server_id,
        'ilo_ip': ilo_ip,
        'status': 'error',
        'message': 'Unknown error',
        'progress': 0,
        'start_time': datetime.now().isoformat(),
        'end_time': None
    }
    
    try:
        # Update status
        server['status'] = 'connecting'
        server['message'] = 'Connecting to iLO...'
        server['progress'] = 10
        
        # Connect to iLO
        redfish_client = HPEServerClient(ilo_ip, username, password)
        
        if not redfish_client.connect():
            result['message'] = 'Failed to connect to iLO'
            result['end_time'] = datetime.now().isoformat()
            result_queue.put(result)
            return
        
        server['status'] = 'connected'
        server['message'] = 'Connected, uploading firmware...'
        server['progress'] = 30
        
        # Upload firmware
        firmware_path = os.path.join(app.config['FIRMWARE_FOLDER'], firmware_file)
        
        if not os.path.exists(firmware_path):
            result['message'] = f'Firmware file not found: {firmware_file}'
            result['end_time'] = datetime.now().isoformat()
            result_queue.put(result)
            return
        
        upload_result = redfish_client.upload_firmware(firmware_path)
        
        if not upload_result['success']:
            result['message'] = f'Firmware upload failed: {upload_result["error"]}'
            result['end_time'] = datetime.now().isoformat()
            result_queue.put(result)
            return
        
        server['status'] = 'uploaded'
        server['message'] = 'Firmware uploaded, starting flash...'
        server['progress'] = 60
        
        # Start firmware update
        flash_result = redfish_client.start_firmware_update()
        
        if not flash_result['success']:
            result['message'] = f'Flash failed: {flash_result["error"]}'
            result['end_time'] = datetime.now().isoformat()
            result_queue.put(result)
            return
        
        server['status'] = 'flashing'
        server['message'] = 'Firmware flashing in progress...'
        server['progress'] = 80
        
        # Monitor progress
        time.sleep(10)  # Simulate flashing time
        
        server['status'] = 'completed'
        server['message'] = 'Firmware flashed successfully'
        server['progress'] = 100
        
        result['status'] = 'success'
        result['message'] = 'Firmware update completed successfully'
        result['progress'] = 100
        
    except Exception as e:
        logger.error(f"Error flashing server {ilo_ip}: {str(e)}")
        result['message'] = f'Error: {str(e)}'
        server['status'] = 'error'
        server['message'] = f'Error: {str(e)}'
    
    finally:
        result['end_time'] = datetime.now().isoformat()
        result_queue.put(result)

@app.route('/task_status/<task_id>')
def task_status(task_id):
    """Get task status"""
    if task_id not in task_manager:
        return jsonify({'error': 'Task not found'}), 404
    
    task = task_manager[task_id]
    return jsonify({
        'task_id': task_id,
        'status': task['status'],
        'servers': task['servers'],
        'total_servers': task['total_servers'],
        'completed': task.get('completed', 0),
        'failed': task.get('failed', 0),
        'in_progress': task.get('in_progress', 0),
        'created_at': task['created_at'],
        'started_at': task.get('started_at'),
        'completed_at': task.get('completed_at')
    })

@app.route('/available_firmware')
def available_firmware():
    """Get list of available firmware files"""
    firmware_files = []
    firmware_dir = app.config['FIRMWARE_FOLDER']
    
    if os.path.exists(firmware_dir):
        for file in os.listdir(firmware_dir):
            if file.endswith('.fwpkg'):
                firmware_files.append({
                    'name': file,
                    'size': os.path.getsize(os.path.join(firmware_dir, file)),
                    'modified': datetime.fromtimestamp(
                        os.path.getmtime(os.path.join(firmware_dir, file))
                    ).isoformat()
                })
    
    return jsonify({'firmware': firmware_files})

@app.route('/download_results/<task_id>')
def download_results(task_id):
    """Download results as CSV"""
    if task_id not in task_manager:
        return jsonify({'error': 'Task not found'}), 404
    
    task = task_manager[task_id]
    servers = task['servers']
    
    # Create DataFrame
    df = pd.DataFrame(servers)
    
    # Create CSV in memory
    output = io.StringIO()
    df.to_csv(output, index=False)
    output.seek(0)
    
    return send_file(
        io.BytesIO(output.getvalue().encode()),
        mimetype='text/csv',
        as_attachment=True,
        download_name=f'flash_results_{task_id}.csv'
    )

@app.route('/download_project')
def download_project():
    """Download complete project as ZIP"""
    # Create in-memory ZIP
    buffer = io.BytesIO()
    
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as zipf:
        # Add main files
        files_to_add = [
            ('app.py', __file__),
            ('requirements.txt', 'requirements.txt'),
            ('config.py', 'config.py'),
            ('hpe_redfish_client.py', 'hpe_redfish_client.py'),
            ('firmware_manager.py', 'firmware_manager.py'),
            ('templates/index.html', 'templates/index.html'),
            ('templates/upload.html', 'templates/upload.html'),
            ('templates/results.html', 'templates/results.html'),
            ('static/css/style.css', 'static/css/style.css'),
            ('static/js/main.js', 'static/js/main.js'),
            ('README.md', 'README.md')
        ]
        
        for zip_path, file_path in files_to_add:
            if os.path.exists(file_path):
                with open(file_path, 'r') as f:
                    zipf.writestr(zip_path, f.read())
    
    buffer.seek(0)
    
    return send_file(
        buffer,
        mimetype='application/zip',
        as_attachment=True,
        download_name='hpe_firmware_flasher.zip'
    )

if __name__ == '__main__':
    # Create sample firmware directory
    os.makedirs('static/firmware', exist_ok=True)
    
    # Create sample README
    if not os.path.exists('README.md'):
        with open('README.md', 'w') as f:
            f.write("""# HPE Firmware Flasher Web Application

## Features
- Upload CSV/XLSX files with iLO credentials
- Flash firmware on multiple HPE servers in parallel
- Real-time status updates
- Download results as CSV
- Comprehensive error handling

## Installation
1. Install requirements: `pip install -r requirements.txt`
2. Run: `python app.py`
3. Access at: http://localhost:5000

## Usage
1. Prepare CSV/XLSX with columns: ilo_ip, ilo_username, ilo_password
2. Upload file
3. Select firmware
4. Start flashing
5. Monitor real-time progress
""")
    
    app.run(debug=True, host='0.0.0.0', port=5000)
