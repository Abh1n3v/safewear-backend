# ============================================================
# SafeWear Backend — FastAPI Server
# Team A writes this
# Run with: uvicorn main:app --reload
# ============================================================

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
from dotenv import load_dotenv
import os

# Load .env file
load_dotenv()

app = FastAPI(title="SafeWear Backend")

# Allow requests from anywhere (needed for Android app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================
# DATA MODELS
# This tells FastAPI exactly what JSON the earring will send
# ============================================================

class SOSAlert(BaseModel):
    device_id: str
    alert_type: str
    trigger: Optional[str] = None
    latitude: str
    longitude: str
    heart_rate: Optional[int] = None
    timestamp: str
    battery_pct: Optional[int] = None

class LocationUpdate(BaseModel):
    device_id: str
    latitude: str
    longitude: str
    timestamp: str

# ============================================================
# IN-MEMORY STORAGE
# For hackathon this is fine — no database needed yet
# ============================================================

alerts_db    = []
locations_db = {}

# ============================================================
# ENDPOINTS
# ============================================================

# Health check
@app.get("/health")
def health():
    return {
        "status": "ok",
        "uptime": "running",
        "total_alerts": len(alerts_db)
    }


# POST /sos — earring calls this when SOS is triggered
@app.post("/sos")
async def receive_sos(alert: SOSAlert):

    # Build the alert object
    alert_dict = alert.dict()
    alert_dict["id"]          = len(alerts_db) + 1
    alert_dict["received_at"] = datetime.now().isoformat()

    # Save it in memory
    alerts_db.append(alert_dict)

    # Save latest location
    locations_db[alert.device_id] = {
        "latitude":   alert.latitude,
        "longitude":  alert.longitude,
        "updated_at": datetime.now().isoformat()
    }

    print(f"[SOS] Device: {alert.device_id}")
    print(f"[SOS] Location: {alert.latitude}, {alert.longitude}")
    print(f"[SOS] Heart rate: {alert.heart_rate} bpm")
    print(f"[SOS] Trigger: {alert.trigger}")

    # Send WhatsApp alert
    whatsapp_result = send_whatsapp_alert(alert_dict)

    return {
        "status":   "received",
        "alert_id": alert_dict["id"],
        "whatsapp": whatsapp_result
    }


# POST /location — earring sends this every 2 minutes during tracking
@app.post("/location")
def update_location(update: LocationUpdate):

    locations_db[update.device_id] = {
        "latitude":   update.latitude,
        "longitude":  update.longitude,
        "updated_at": datetime.now().isoformat()
    }

    print(f"[TRACK] {update.device_id} @ {update.latitude}, {update.longitude}")

    return {"status": "ok"}


# GET /location/{device_id} — Android app calls this for live map
@app.get("/location/{device_id}")
def get_location(device_id: str):

    loc = locations_db.get(device_id)

    if not loc:
        raise HTTPException(
            status_code=404,
            detail="Device not found or has not sent location yet"
        )

    return loc


# GET /alerts — Android app calls this for alert history
@app.get("/alerts")
def get_alerts(device_id: Optional[str] = None):

    if device_id:
        filtered = [a for a in alerts_db if a["device_id"] == device_id]
    else:
        filtered = alerts_db

    # Return last 50 alerts, newest first
    return list(reversed(filtered[-50:]))


# ============================================================
# WHATSAPP ALERT via Twilio
# ============================================================

def send_whatsapp_alert(alert: dict) -> str:

    sid     = os.getenv("TWILIO_SID")
    token   = os.getenv("TWILIO_TOKEN")
    from_no = os.getenv("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")
    numbers = os.getenv("GUARDIAN_NUMBERS", "")

    # If Twilio is not set up yet, skip silently
    if not sid or not token:
        print("[WhatsApp] Twilio not configured yet — skipping")
        return "twilio_not_configured"

    if not numbers:
        print("[WhatsApp] No guardian numbers set — skipping")
        return "no_guardian_numbers"

    from twilio.rest import Client
    client = Client(sid, token)

    lat   = alert["latitude"]
    lng   = alert["longitude"]
    maps  = f"https://maps.google.com/?q={lat},{lng}"

    message = (
        f"🚨 SafeWear SOS Alert!\n\n"
        f"Device: {alert['device_id']}\n"
        f"Trigger: {alert.get('trigger', 'unknown')}\n"
        f"Heart rate: {alert.get('heart_rate', '?')} bpm\n"
        f"Battery: {alert.get('battery_pct', '?')}%\n\n"
        f"Live location:\n{maps}\n\n"
        f"Time: {alert['received_at']}"
    )

    sent_count = 0

    for number in numbers.split(","):
        number = number.strip()
        if not number:
            continue
        try:
            client.messages.create(
                from_=from_no,
                to=f"whatsapp:{number}",
                body=message
            )
            print(f"[WhatsApp] Alert sent to {number}")
            sent_count += 1
        except Exception as e:
            print(f"[WhatsApp] Failed for {number}: {e}")

    return f"sent_to_{sent_count}_guardians"