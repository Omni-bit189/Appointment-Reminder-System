@echo off
echo Starting Appointment Reminder Docker Stack...
docker-compose up -d --build

echo.
echo Starting Tailscale Funnel on port 80...
echo (Press Ctrl+C to stop the funnel and exit)
echo.
tailscale funnel 80
