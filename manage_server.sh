#!/bin/bash

case "$1" in
  start)
    echo "Starting PostgreSQL and FastAPI in Docker..."
    sudo docker-compose up -d --build
    
    echo "Starting Tailscale Funnel on port 8443 in the background..."
    # Run funnel in the background and save its Process ID (PID)
    tailscale funnel 8443 > funnel.log 2>&1 &
    echo $! > funnel.pid
    
    echo "================================================="
    echo "Server is LIVE!"
    echo "Logs are being written to funnel.log"
    echo "To stop the server, run: ./manage_server.sh stop"
    echo "================================================="
    ;;
    
  stop)
    echo "Stopping Tailscale Funnel..."
    if [ -f funnel.pid ]; then
      kill $(cat funnel.pid) 2>/dev/null
      rm funnel.pid
    else
      # Fallback if PID file is missing
      pkill -f "tailscale funnel 8443" 2>/dev/null
    fi
    
    echo "Stopping Docker containers..."
    sudo docker-compose down
    
    echo "================================================="
    echo "Server has been fully shut down."
    echo "================================================="
    ;;
    
  *)
    echo "Usage: $0 {start|stop}"
    echo "Example: ./manage_server.sh start"
    exit 1
esac
