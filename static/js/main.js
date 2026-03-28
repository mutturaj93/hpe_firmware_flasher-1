// Global variables
let currentTaskId = null;
let statusInterval = null;
let servers = [];

// Initialize
$(document).ready(function() {
    loadFirmwareList();
    setupFileUpload();
});

// File upload handling
function setupFileUpload() {
    const uploadArea = $('#uploadArea');
    const fileInput = $('#fileInput');
    
    // Click to upload
    uploadArea.on('click', function(e) {
        if (!$(e.target).is('button')) {
            fileInput.click();
        }
    });
    
    // File selection
    fileInput.on('change', function() {
        if (this.files.length > 0) {
            uploadFile(this.files[0]);
        }
    });
    
    // Drag and drop
    uploadArea.on('dragover', function(e) {
        e.preventDefault();
        $(this).addClass('dragover');
    });
    
    uploadArea.on('dragleave', function() {
        $(this).removeClass('dragover');
    });
    
    uploadArea.on('drop', function(e) {
        e.preventDefault();
        $(this).removeClass('dragover');
        
        if (e.originalEvent.dataTransfer.files.length > 0) {
            uploadFile(e.originalEvent.dataTransfer.files[0]);
        }
    });
}

// Upload file to server
function uploadFile(file) {
    const formData = new FormData();
    formData.append('file', file);
    
    $('#fileInfo').html(`
        <i class="fas fa-spinner fa-spin"></i> Processing ${file.name}...
    `);
    
    $.ajax({
        url: '/upload',
        type: 'POST',
        data: formData,
        contentType: false,
        processData: false,
        success: function(response) {
            if (response.success) {
                currentTaskId = response.task_id;
                servers = response.servers;
                
                $('#fileInfo').html(`
                    <i class="fas fa-check-circle"></i> 
                    ${file.name} processed successfully (${response.total} servers found)
                `);
                
                displayServers(servers);
                $('#serverList').show();
                updateProgressStats();
                
                // Enable start button if firmware is selected
                if ($('#firmwareSelect').val()) {
                    $('#startBtn').prop('disabled', false);
                }
            } else {
                $('#fileInfo').html(`
                    <i class="fas fa-exclamation-circle"></i> 
                    Error: ${response.error}
                `);
            }
        },
        error: function() {
            $('#fileInfo').html(`
                <i class="fas fa-exclamation-circle"></i> 
                Upload failed. Please try again.
            `);
        }
    });
}

// Display servers in grid
function displayServers(servers) {
    const serverGrid = $('#serverGrid');
    serverGrid.empty();
    
    servers.forEach(server => {
        serverGrid.append(`
            <div class="server-item" data-id="${server.id}">
                <div class="ip">${server.ilo_ip}</div>
                <div class="user">${server.ilo_username}</div>
                <div class="status-badge status-${server.status}">${server.status}</div>
            </div>
        `);
    });
    
    $('#totalServers').text(servers.length);
}

// Load firmware list
function loadFirmwareList() {
    $.get('/available_firmware', function(response) {
        const select = $('#firmwareSelect');
        select.empty();
        select.append('<option value="">Select firmware file...</option>');
        
        response.firmware.forEach(fw => {
            const sizeMB = (fw.size / (1024 * 1024)).toFixed(2);
            select.append(`
                <option value="${fw.name}">
                    ${fw.name} (${sizeMB} MB)
                </option>
            `);
        });
    });
}

// Firmware selection
$('#firmwareSelect').on('change', function() {
    const selected = $(this).val();
    
    if (selected) {
        $.get('/available_firmware', function(response) {
            const firmware = response.firmware.find(fw => fw.name === selected);
            
            if (firmware) {
                $('#firmwareInfo').html(`
                    <div class="firmware-details">
                        <strong>Selected:</strong> ${firmware.name}<br>
                        <strong>Size:</strong> ${(firmware.size / (1024 * 1024)).toFixed(2)} MB<br>
                        <strong>Modified:</strong> ${new Date(firmware.modified).toLocaleString()}
                    </div>
                `);
                
                // Enable start button if servers are loaded
                if (servers.length > 0) {
                    $('#startBtn').prop('disabled', false);
                }
            }
        });
    } else {
        $('#firmwareInfo').empty();
        $('#startBtn').prop('disabled', true);
    }
});

// Start flashing process
function startFlashing() {
    if (!currentTaskId || !$('#firmwareSelect').val()) {
        alert('Please upload server list and select firmware first');
        return;
    }
    
    $('#startBtn').prop('disabled', true).html('<i class="fas fa-spinner fa-spin"></i> Starting...');
    
    $.ajax({
        url: '/start_flash',
        type: 'POST',
        contentType: 'application/json',
        data: JSON.stringify({
            task_id: currentTaskId,
            firmware_file: $('#firmwareSelect').val()
        }),
        success: function(response) {
            if (response.success) {
                $('#startBtn').html('<i class="fas fa-check"></i> Started');
                startStatusPolling();
                $('#downloadBtn').prop('disabled', false);
            } else {
                alert('Error: ' + response.error);
                $('#startBtn').prop('disabled', false).html('<i class="fas fa-play"></i> Start Flashing');
            }
        },
        error: function() {
            alert('Failed to start flashing process');
            $('#startBtn').prop('disabled', false).html('<i class="fas fa-play"></i> Start Flashing');
        }
    });
}

// Start polling for status updates
function startStatusPolling() {
    if (statusInterval) {
        clearInterval(statusInterval);
    }
    
    statusInterval = setInterval(function() {
        updateTaskStatus();
    }, 2000);
}

// Update task status
function updateTaskStatus() {
    if (!currentTaskId) return;
    
    $.get(`/task_status/${currentTaskId}`, function(response) {
        if (response.error) {
            console.error('Error fetching status:', response.error);
            return;
        }
        
        // Update servers
        servers = response.servers;
        
        // Update progress stats
        updateProgressStats();
        
        // Update server progress display
        updateServerProgress(servers);
        
        // Update overall progress
        const completedCount = servers.filter(s => s.status === 'completed').length;
        const totalCount = servers.length;
        const progressPercent = totalCount > 0 ? (completedCount / totalCount) * 100 : 0;
        
        $('#overallProgress').css('width', `${progressPercent}%`);
        
        // Check if task is completed
        if (response.status === 'completed') {
            clearInterval(statusInterval);
            $('#startBtn').html('<i class="fas fa-check-circle"></i> Completed');
            
            // Show completion message
            const completed = response.completed || 0;
            const failed = response.failed || 0;
            
            if (failed === 0) {
                showNotification('success', 'All servers completed successfully!');
            } else {
                showNotification('warning', `Completed: ${completed}, Failed: ${failed}`);
            }
        }
    });
}

// Update progress statistics
function updateProgressStats() {
    if (!servers.length) return;
    
    const completed = servers.filter(s => s.status === 'completed').length;
    const inProgress = servers.filter(s => 
        ['connecting', 'connected', 'uploaded', 'flashing'].includes(s.status)
    ).length;
    const failed = servers.filter(s => s.status === 'error').length;
    
    $('#completedServers').text(completed);
    $('#inProgressServers').text(inProgress);
    $('#failedServers').text(failed);
}

// Update server progress display
function updateServerProgress(servers) {
    const container = $('#serverProgress');
    container.empty();
    
    servers.forEach(server => {
        container.append(`
            <div class="server-progress-item">
                <div class="server-header">
                    <div class="server-ip">
                        <i class="fas fa-server"></i> ${server.ilo_ip}
                        <span class="server-user">(${server.ilo_username})</span>
                    </div>
                    <div class="server-status status-${server.status}">
                        ${server.status.toUpperCase()}
                    </div>
                </div>
                <div class="server-message">${server.message}</div>
                <div class="server-progress-bar">
                    <div class="server-progress-fill" style="width: ${server.progress || 0}%"></div>
                </div>
                <div class="server-time">
                    ${server.start_time ? 'Started: ' + formatTime(server.start_time) : ''}
                    ${server.end_time ? ' | Completed: ' + formatTime(server.end_time) : ''}
                </div>
            </div>
        `);
    });
}

// Format time for display
function formatTime(isoString) {
    const date = new Date(isoString);
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

// Refresh firmware list
function refreshFirmware() {
    $('#firmwareSelect').val('');
    $('#firmwareInfo').empty();
    loadFirmwareList();
    showNotification('info', 'Firmware list refreshed');
}

// Download results
function downloadResults() {
    if (!currentTaskId) {
        alert('No task available to download');
        return;
    }
    
    window.location.href = `/download_results/${currentTaskId}`;
}

// Show notification
function showNotification(type, message) {
    const notification = $(`
        <div class="notification notification-${type}">
            <i class="fas fa-${type === 'success' ? 'check-circle' : type === 'error' ? 'exclamation-circle' : 'info-circle'}"></i>
            ${message}
        </div>
    `);
    
    $('body').append(notification);
    
    // Animate in
    setTimeout(() => {
        notification.addClass('show');
    }, 10);
    
    // Remove after 5 seconds
    setTimeout(() => {
        notification.removeClass('show');
        setTimeout(() => {
            notification.remove();
        }, 300);
    }, 5000);
}

// Add notification styles
$('head').append(`
    <style>
        .notification {
            position: fixed;
            top: 20px;
            right: 20px;
            padding: 15px 25px;
            border-radius: 8px;
            color: white;
            font-weight: 600;
            box-shadow: 0 5px 15px rgba(0,0,0,0.2);
            transform: translateX(100%);
            opacity: 0;
            transition: all 0.3s ease;
            z-index: 1000;
            display: flex;
            align-items: center;
            gap: 10px;
        }
        
        .notification.show {
            transform: translateX(0);
            opacity: 1;
        }
        
        .notification-success {
            background: linear-gradient(135deg, #2ecc71, #27ae60);
        }
        
        .notification-error {
            background: linear-gradient(135deg, #e74c3c, #c0392b);
        }
        
        .notification-info {
            background: linear-gradient(135deg, #3498db, #2980b9);
        }
        
        .notification-warning {
            background: linear-gradient(135deg, #f39c12, #d35400);
        }
    </style>
`);
