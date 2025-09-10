#!/usr/bin/env python3
"""
Log Aggregator for Odoo Platform
Collects and processes logs from various services
"""

import asyncio
import json
import logging
import os
from datetime import datetime
from typing import Dict, List, Optional

import redis
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

logger = logging.getLogger(__name__)

class LogAggregator:
    def __init__(self, redis_url: str):
        self.redis_client = redis.Redis.from_url(redis_url)
        self.connected_clients = set()
        
    async def process_log(self, log_data: Dict):
        """Process incoming log data"""
        try:
            # Add timestamp if not present
            if 'timestamp' not in log_data:
                log_data['timestamp'] = datetime.now().isoformat()
            
            # Store in Redis for persistence
            log_key = f"logs:{log_data.get('service', 'unknown')}:{datetime.now().strftime('%Y%m%d')}"
            self.redis_client.lpush(log_key, json.dumps(log_data))
            
            # Keep only last 1000 logs per service per day
            self.redis_client.ltrim(log_key, 0, 999)
            
            # Broadcast to connected WebSocket clients
            await self.broadcast_log(log_data)
            
        except Exception as e:
            logger.error(f"Error processing log: {e}")
    
    async def broadcast_log(self, log_data: Dict):
        """Broadcast log to all connected WebSocket clients"""
        if self.connected_clients:
            message = json.dumps(log_data)
            disconnected = set()
            
            for client in self.connected_clients:
                try:
                    await client.send_text(message)
                except:
                    disconnected.add(client)
            
            # Remove disconnected clients
            self.connected_clients -= disconnected
    
    async def get_logs(self, service: str = None, limit: int = 100) -> List[Dict]:
        """Get logs from Redis"""
        try:
            logs = []
            
            if service:
                # Get logs for specific service
                log_key = f"logs:{service}:{datetime.now().strftime('%Y%m%d')}"
                raw_logs = self.redis_client.lrange(log_key, 0, limit - 1)
            else:
                # Get logs from all services
                pattern = f"logs:*:{datetime.now().strftime('%Y%m%d')}"
                keys = self.redis_client.keys(pattern)
                
                raw_logs = []
                for key in keys[:10]:  # Limit to 10 services
                    service_logs = self.redis_client.lrange(key, 0, 10)
                    raw_logs.extend(service_logs)
                
                # Sort by timestamp and limit
                raw_logs = sorted(raw_logs, reverse=True)[:limit]
            
            for raw_log in raw_logs:
                try:
                    log_data = json.loads(raw_log)
                    logs.append(log_data)
                except json.JSONDecodeError:
                    continue
            
            return logs
            
        except Exception as e:
            logger.error(f"Error getting logs: {e}")
            return []
    
    async def connect_websocket(self, websocket: WebSocket):
        """Connect WebSocket client"""
        await websocket.accept()
        self.connected_clients.add(websocket)
        logger.info(f"WebSocket client connected. Total clients: {len(self.connected_clients)}")
    
    async def disconnect_websocket(self, websocket: WebSocket):
        """Disconnect WebSocket client"""
        self.connected_clients.discard(websocket)
        logger.info(f"WebSocket client disconnected. Total clients: {len(self.connected_clients)}")

# Initialize FastAPI app
app = FastAPI(title="Log Aggregator", version="1.0.0")

# Initialize log aggregator
log_aggregator = LogAggregator("redis://redis:6379")

@app.get("/")
async def get_logs_page():
    """Serve logs page"""
    html_content = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Odoo Platform Logs</title>
        <style>
            body { font-family: Arial, sans-serif; margin: 20px; }
            .log-container { background: #1e1e1e; color: #d4d4d4; padding: 20px; border-radius: 5px; height: 500px; overflow-y: auto; }
            .log-entry { margin-bottom: 10px; padding: 5px; border-left: 3px solid #007acc; }
            .log-error { border-left-color: #f14c4c; }
            .log-warning { border-left-color: #ffa500; }
            .log-info { border-left-color: #007acc; }
            .log-debug { border-left-color: #6a9955; }
            .timestamp { color: #808080; font-size: 0.9em; }
            .service { color: #4ec9b0; font-weight: bold; }
            .level { color: #dcdcaa; font-weight: bold; }
            .message { margin-left: 10px; }
            .controls { margin-bottom: 20px; }
            .controls select, .controls input { margin-right: 10px; padding: 5px; }
        </style>
    </head>
    <body>
        <h1>Odoo Platform Logs</h1>
        <div class="controls">
            <select id="serviceFilter">
                <option value="">All Services</option>
                <option value="dashboard">Dashboard</option>
                <option value="cicd-worker">CI/CD Worker</option>
                <option value="nginx">Nginx</option>
                <option value="postgres">PostgreSQL</option>
                <option value="redis">Redis</option>
            </select>
            <input type="number" id="limitInput" value="100" min="10" max="1000" placeholder="Limit">
            <button onclick="loadLogs()">Load Logs</button>
            <button onclick="connectWebSocket()">Live Stream</button>
            <button onclick="disconnectWebSocket()">Stop Stream</button>
        </div>
        <div id="logContainer" class="log-container"></div>
        
        <script>
            let ws = null;
            
            function loadLogs() {
                const service = document.getElementById('serviceFilter').value;
                const limit = document.getElementById('limitInput').value;
                
                let url = `/api/logs?limit=${limit}`;
                if (service) url += `&service=${service}`;
                
                fetch(url)
                    .then(response => response.json())
                    .then(logs => displayLogs(logs))
                    .catch(error => console.error('Error loading logs:', error));
            }
            
            function displayLogs(logs) {
                const container = document.getElementById('logContainer');
                container.innerHTML = '';
                
                logs.forEach(log => {
                    const logEntry = document.createElement('div');
                    logEntry.className = `log-entry log-${log.level || 'info'}`;
                    
                    const timestamp = new Date(log.timestamp).toLocaleString();
                    const service = log.service || 'unknown';
                    const level = log.level || 'info';
                    const message = log.message || JSON.stringify(log);
                    
                    logEntry.innerHTML = `
                        <span class="timestamp">[${timestamp}]</span>
                        <span class="service">[${service}]</span>
                        <span class="level">[${level.toUpperCase()}]</span>
                        <span class="message">${message}</span>
                    `;
                    
                    container.appendChild(logEntry);
                });
                
                container.scrollTop = container.scrollHeight;
            }
            
            function connectWebSocket() {
                if (ws) return;
                
                ws = new WebSocket('ws://localhost:8002/ws/logs');
                
                ws.onopen = function() {
                    console.log('WebSocket connected');
                };
                
                ws.onmessage = function(event) {
                    const log = JSON.parse(event.data);
                    const container = document.getElementById('logContainer');
                    
                    const logEntry = document.createElement('div');
                    logEntry.className = `log-entry log-${log.level || 'info'}`;
                    
                    const timestamp = new Date(log.timestamp).toLocaleString();
                    const service = log.service || 'unknown';
                    const level = log.level || 'info';
                    const message = log.message || JSON.stringify(log);
                    
                    logEntry.innerHTML = `
                        <span class="timestamp">[${timestamp}]</span>
                        <span class="service">[${service}]</span>
                        <span class="level">[${level.toUpperCase()}]</span>
                        <span class="message">${message}</span>
                    `;
                    
                    container.appendChild(logEntry);
                    container.scrollTop = container.scrollHeight;
                };
                
                ws.onclose = function() {
                    console.log('WebSocket disconnected');
                    ws = null;
                };
            }
            
            function disconnectWebSocket() {
                if (ws) {
                    ws.close();
                    ws = null;
                }
            }
            
            // Load logs on page load
            loadLogs();
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)

@app.get("/api/logs")
async def get_logs(service: str = None, limit: int = 100):
    """Get logs API endpoint"""
    logs = await log_aggregator.get_logs(service, limit)
    return logs

@app.post("/api/logs")
async def receive_log(log_data: Dict):
    """Receive log data"""
    await log_aggregator.process_log(log_data)
    return {"status": "received"}

@app.websocket("/ws/logs")
async def websocket_logs(websocket: WebSocket):
    """WebSocket endpoint for live logs"""
    await log_aggregator.connect_websocket(websocket)
    try:
        while True:
            # Keep connection alive
            await websocket.receive_text()
    except WebSocketDisconnect:
        await log_aggregator.disconnect_websocket(websocket)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
