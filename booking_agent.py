"""
ProGumi Booking Agent - Google Calendar + Gmail integráció
"""
import json, os, hashlib, base64, sqlite3
from datetime import datetime, timedelta, timezone
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

# Paths
N8N_DB = os.path.expanduser("~/.n8n/database.sqlite")
N8N_KEY = "1KZ9QbUtm/8Zh6wUn3Vtcao2d3PtQsC1"
HERMES_TOKEN = os.path.expanduser("~/.hermes/google_token.json")
CONFIG_PATH = "/root/hermes/projects/progumi/config.json"

# Cache for credentials
_calendar_service = None
_gmail_service = None

def _decrypt_n8n_data(encrypted_b64):
    """Decrypt n8n AES-encrypted credential data."""
    raw = base64.b64decode(encrypted_b64)
    salt = raw[8:16]
    data = N8N_KEY.encode('utf-8') + salt
    d1 = hashlib.md5(data).digest()
    d2 = hashlib.md5(d1 + data).digest()
    d3 = hashlib.md5(d2 + data).digest()
    key = d1 + d2
    iv = d3
    from Crypto.Cipher import AES
    cipher = AES.new(key, AES.MODE_CBC, iv=iv)
    pt = cipher.decrypt(raw[16:])
    pad = pt[-1]
    if pad < 16:
        pt = pt[:-pad]
    return json.loads(pt.decode('utf-8'))

def _get_calendar_service():
    """Get Google Calendar service using n8n's stored credential."""
    global _calendar_service
    if _calendar_service:
        return _calendar_service
    
    conn = sqlite3.connect(N8N_DB)
    row = conn.execute(
        "SELECT data FROM credentials_entity WHERE id = '8bOiVfFRQDVdvfM8'"
    ).fetchone()
    conn.close()
    
    if not row:
        raise Exception("N8N Calendar credential not found")
    
    cred_data = _decrypt_n8n_data(row[0])
    oauth = cred_data['oauthTokenData']
    
    creds = Credentials(
        token=oauth['access_token'],
        refresh_token=oauth['refresh_token'],
        token_uri='https://oauth2.googleapis.com/token',
        client_id=cred_data['clientId'],
        client_secret=cred_data['clientSecret'],
        scopes=['https://www.googleapis.com/auth/calendar']
    )
    
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    
    _calendar_service = build('calendar', 'v3', credentials=creds)
    return _calendar_service

def _get_gmail_service():
    """Get Gmail service using Hermes stored token."""
    global _gmail_service
    if _gmail_service:
        return _gmail_service
    
    with open(HERMES_TOKEN) as f:
        td = json.load(f)
    
    creds = Credentials(
        token=td.get('token'),
        refresh_token=td.get('refresh_token'),
        token_uri=td.get('token_uri', 'https://oauth2.googleapis.com/token'),
        client_id=td.get('client_id'),
        client_secret=td.get('client_secret'),
        scopes=td.get('scopes', [])
    )
    
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    
    _gmail_service = build('gmail', 'v1', credentials=creds)
    return _gmail_service

def load_config():
    """Load ProGumi config."""
    with open(CONFIG_PATH) as f:
        return json.load(f)

def get_bookings(date=None):
    """Get bookings from the database."""
    db_path = "/root/hermes/projects/progumi/booking.db"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    
    if date:
        rows = conn.execute(
            "SELECT * FROM bookings WHERE date(start_time) = ? AND status = 'confirmed'",
            (date,)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM bookings WHERE status = 'confirmed' ORDER BY start_time"
        ).fetchall()
    
    conn.close()
    return [dict(r) for r in rows]

def check_available_slots(date_str):
    """Check available time slots for a given date."""
    config = load_config()
    day_names = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
    
    # Parse date
    date = datetime.strptime(date_str, '%Y-%m-%d').date()
    day_name = day_names[date.weekday()]
    
    # Check if open
    hours = config['company']['opening_hours'].get(day_name)
    if not hours:
        return {'date': date_str, 'available': False, 'reason': 'Zárva'}
    
    # Get existing bookings for this day
    service = _get_calendar_service()
    
    day_start = datetime.combine(date, datetime.min.time()).replace(tzinfo=timezone(timedelta(hours=2)))
    day_end = datetime.combine(date, datetime.max.time()).replace(tzinfo=timezone(timedelta(hours=2)))
    
    events_result = service.events().list(
        calendarId='primary',
        timeMin=day_start.isoformat(),
        timeMax=day_end.isoformat(),
        singleEvents=True,
        orderBy='startTime'
    ).execute()
    
    existing = []
    for e in events_result.get('items', []):
        start = e['start'].get('dateTime', e['start'].get('date'))
        end = e['end'].get('dateTime', e['end'].get('date'))
        if start and end:
            existing.append({
                'start': start,
                'end': end,
                'summary': e.get('summary', '')
            })
    
    # Calculate available slots (30 min intervals)
    open_time = hours['open']  # "08:00"
    close_time = hours['close']  # "17:00"
    break_start = hours.get('break_start')
    break_end = hours.get('break_end')
    
    oh, om = map(int, open_time.split(':'))
    ch, cm = map(int, close_time.split(':'))
    
    slot_start = datetime.combine(date, datetime.min.time()).replace(hour=oh, minute=om, tzinfo=timezone(timedelta(hours=2)))
    slot_end = datetime.combine(date, datetime.min.time()).replace(hour=ch, minute=cm, tzinfo=timezone(timedelta(hours=2)))
    
    slots = []
    current = slot_start
    while current < slot_end:
        slot_end_time = current + timedelta(minutes=60)  # 1 hour slots
        
        # Check break
        if break_start and break_end:
            bs_h, bs_m = map(int, break_start.split(':'))
            be_h, be_m = map(int, break_end.split(':'))
            break_s = datetime.combine(date, datetime.min.time()).replace(hour=bs_h, minute=bs_m, tzinfo=timezone(timedelta(hours=2)))
            break_e = datetime.combine(date, datetime.min.time()).replace(hour=be_h, minute=be_m, tzinfo=timezone(timedelta(hours=2)))
            if current >= break_s and current < break_e:
                current = break_e
                continue
        
        # Check conflict with existing events
        conflict = False
        for ex in existing:
            ex_start = datetime.fromisoformat(ex['start'])
            ex_end = datetime.fromisoformat(ex['end'])
            if current < ex_end and slot_end_time > ex_start:
                conflict = True
                break
        
        if not conflict:
            slots.append(current.strftime('%H:%M'))
        
        current += timedelta(minutes=60)
    
    return {
        'date': date_str,
        'available': len(slots) > 0,
        'slots': slots,
        'open': f"{open_time}-{close_time}",
        'existing_bookings': len(existing)
    }

def create_booking(customer_name, customer_email, customer_phone, service_name,
                   start_time, end_time, car_brand='', car_type='', 
                   license_plate='', notes='', date='', time=''):
    """Create a booking: Calendar event + database entry + email."""
    config = load_config()
    
    # 1. Create Google Calendar event
    service = _get_calendar_service()
    
    event = {
        'summary': f"{service_name} - {customer_name}",
        'description': (
            f"Auto: {car_brand} {car_type}\n"
            f"Rendszam: {license_plate}\n"
            f"Email: {customer_email}\n"
            f"Tel: {customer_phone}\n"
            f"Megjegyzes: {notes}"
        ),
        'start': {
            'dateTime': start_time,
            'timeZone': 'Europe/Budapest',
        },
        'end': {
            'dateTime': end_time,
            'timeZone': 'Europe/Budapest',
        },
        'reminders': {
            'useDefault': True
        }
    }
    
    created = service.events().insert(calendarId='primary', body=event).execute()
    event_id = created['id']
    
    # 2. Save to SQLite database
    db_path = "/root/hermes/projects/progumi/booking.db"
    conn = sqlite3.connect(db_path)
    import uuid
    booking_id = str(uuid.uuid4())[:8]
    
    conn.execute(
        """INSERT INTO bookings 
        (id, company_id, customer_name, customer_email, customer_phone, service_id,
         car_brand, car_type, license_plate, notes, start_time, end_time, 
         status, google_event_id, created_at)
        VALUES (?, ?, ?, ?, ?, (SELECT id FROM services WHERE name = ? LIMIT 1),
         ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))""",
        (booking_id, config['company']['id'], customer_name, customer_email, 
         customer_phone, service_name, car_brand, car_type, license_plate, notes,
         start_time, end_time, 'confirmed', event_id)
    )
    conn.commit()
    conn.close()
    
    return {
        'booking_id': booking_id,
        'event_id': event_id,
        'html_link': created.get('htmlLink', '')
    }

def send_confirmation_email(customer_name, customer_email, service_name, date, time):
    """Send confirmation email using Himalaya CLI with App Password."""
    import subprocess, shlex
    
    html_body = f"""<html>
<body style="font-family:Arial;color:#333;">
<h2 style="color:#2563eb;">Köszönjük a foglalást! ✅</h2>
<p>Kedves <b>{customer_name}</b>,</p>
<p>Az alábbi időpontot foglaltad le a <b>ProGumi Pneuszerviz</b>-nél:</p>
<table style="border:1px solid #ddd;padding:10px;margin:10px 0;">
<tr><td><b>Szolgáltatás:</b></td><td>{service_name}</td></tr>
<tr><td><b>Dátum:</b></td><td>{date}</td></tr>
<tr><td><b>Időpont:</b></td><td>{time}</td></tr>
<tr><td><b>Cím:</b></td><td>1107 Budapest, Jászberényi út 47.</td></tr>
</table>
<p>Ha mégsem tudsz eljönni, kérlek jelezd előző nap 18:00-ig.</p>
<p>Üdvözlettel,<br>ProGumi Pneuszerviz csapata</p>
</body></html>"""
    
    # Send via Himalaya
    subject = f"Időpont visszaigazolás - ProGumi - {service_name}"
    
    cmd = f'''echo {shlex.quote(html_body)} | himalaya send \
      --to {shlex.quote(customer_email)} \
      --subject {shlex.quote(subject)} \
      --mime-type text/html'''
    
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=15)
    
    if result.returncode != 0:
        print(f"Email send warning: {result.stderr}")
    
    return result.returncode == 0

def send_owner_notification(customer_name, service_name, date, time, customer_phone):
    """Send notification to the business owner."""
    import subprocess, shlex
    
    body = f"📅 Új foglalás!\nÜgyfél: {customer_name}\nSzolgáltatás: {service_name}\nIdőpont: {date} {time}\nTel: {customer_phone}"
    
    cmd = f'himalaya send --to progumi@clawdius.eu --subject "Új foglalás - {customer_name}" --body {shlex.quote(body)}'
    
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=15)
    return result.returncode == 0

def test_connection():
    """Test all connections."""
    result = {'calendar': False, 'gmail': False, 'database': False}
    
    try:
        svc = _get_calendar_service()
        svc.calendarList().list().execute()
        result['calendar'] = True
    except Exception as e:
        result['calendar_error'] = str(e)
    
    try:
        svc = _get_gmail_service()
        svc.users().getProfile(userId='me').execute()
        result['gmail'] = True
    except Exception as e:
        result['gmail_error'] = str(e)
    
    try:
        db_path = "/root/hermes/projects/progumi/booking.db"
        conn = sqlite3.connect(db_path)
        conn.execute("SELECT 1").fetchone()
        conn.close()
        result['database'] = True
    except Exception as e:
        result['database_error'] = str(e)
    
    return result
