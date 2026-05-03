"""
Decrypt n8n Google Calendar credential and use it to call Calendar API directly.
"""
import json, base64, hashlib, os
from Crypto.Cipher import AES
from Crypto.Protocol.KDF import scrypt

N8N_ENCRYPTION_KEY = "1KZ9QbUtm/8Zh6wUn3Vtcao2d3PtQsC1"

def decrypt_n8n_data(encrypted_b64: str, key: str) -> dict:
    """Decrypt n8n encrypted credential data."""
    raw = base64.b64decode(encrypted_b64)
    
    # n8n format: "U2FsdGVkX1" prefix + salt(16) + iv(16) + ciphertext + hmac(32)
    # First 8 bytes: "Salted__"
    if raw[:8] != b"Salted__":
        # Try as raw AES-CBC with the key
        key_bytes = key.encode('utf-8')[:32].ljust(32, b'\0')
        iv = raw[:16]
        ct = raw[16:]
        cipher = AES.new(key_bytes, AES.MODE_CBC, iv=iv)
        pt = cipher.decrypt(ct)
        # Remove PKCS7 padding
        pad = pt[-1]
        if pad < 16:
            pt = pt[:-pad]
        return json.loads(pt.decode('utf-8'))
    
    # n8n v1 format: Salted__ + salt(8) + ciphertext
    salt = raw[8:16]
    
    # Derive key+iv using OpenSSL's EVP_BytesToKey equivalent
    # n8n uses a specific derivation: md5(key+salt) repeated
    data = key.encode('utf-8') + salt
    m = hashlib.md5(data).digest()
    d1 = m
    d2 = hashlib.md5(d1 + data).digest()
    d3 = hashlib.md5(d2 + data).digest()
    
    key_derived = d1 + d2
    iv = d3
    
    ct = raw[16:]
    
    cipher = AES.new(key_derived, AES.MODE_CBC, iv=iv)
    pt = cipher.decrypt(ct)
    
    # Remove PKCS7 padding
    pad = pt[-1]
    if pad < 16:
        pt = pt[:-pad]
    
    return json.loads(pt.decode('utf-8'))

def test_calendar_access(token_data: dict):
    """Test Google Calendar API with the OAuth token."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from datetime import datetime, timedelta, timezone
    
    oauth = token_data.get('oauthTokenData', {})
    creds = Credentials(
        token=oauth.get('access_token'),
        refresh_token=oauth.get('refresh_token'),
        token_uri='https://oauth2.googleapis.com/token',
        client_id=token_data.get('clientId'),
        client_secret=token_data.get('clientSecret'),
        scopes=['https://www.googleapis.com/auth/calendar']
    )
    
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        print("✅ Token refreshed!")
    
    service = build('calendar', 'v3', credentials=creds)
    
    # List calendar list
    cal_list = service.calendarList().list().execute()
    print(f"\n📅 Available calendars:")
    for cal in cal_list.get('items', []):
        print(f"   {cal['summary']} (ID: {cal['id']})")
    
    # Create a test event
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
    event = {
        'summary': 'ProGumi - Teszt foglalás',
        'description': 'Teszt: Opel Astra - +36 30 123 4567',
        'start': {
            'dateTime': tomorrow.replace(hour=10, minute=0).isoformat(),
            'timeZone': 'Europe/Budapest',
        },
        'end': {
            'dateTime': tomorrow.replace(hour=11, minute=0).isoformat(),
            'timeZone': 'Europe/Budapest',
        },
    }
    
    created = service.events().insert(calendarId='primary', body=event).execute()
    print(f"\n✅ Teszt esemény létrehozva!")
    print(f"   Title: {created.get('summary')}")
    print(f"   Link: {created.get('htmlLink')}")
    
    # Delete test
    service.events().delete(calendarId='primary', eventId=created['id']).execute()
    print(f"   🗑️ Törölve (csak teszt volt)")

if __name__ == '__main__':
    encrypted_data = "U2FsdGVkX1+7muoNO/ZL9KLHpWIrAmoPoGZphoZ7G+ETtoMVB+ALqakimeyt6NuXg8PEDTyXpkTzz01EgLuwdo5tRMn7HiPS7YSmL5EgorzkpVl+0NURwCs3e/Ge8niHtMT5RSRvK6OwrGeEfgAU2DsialT2EOuroV+sPfH98Ar8n1f1Pbe1LE84qtSF4EhnRVn07UHq4ui/21I57cAqwRbVSVC+uNycyTZnMyVgWb1ML0x+Vc7WGpBBH0UUAK7ZoIQyuebtk+8JiAzV1J6QOz+KCkDVEmxVUC7vD5hNa1HPTKbCxHUBrpCwmTgfq4nceXmLrrSvk+zuiOaqy6+pwbpHnY7oKmQvN/jAkz3y2m/0Qhf6X+31mU46ec3jzhdWgXwf+E9/GG00UotvqnFKlwvbXxa25q70aFOt4tnZz46EzD0lZwgYd9JuimJ33ZdvR0I9BcdQNeN5AfdAL/LSAZR6q/zSHmLFYISCxvLf0bN7zqtIx7eef3aamWRNHIN98rYqPxDXYUzIQa3eH2CFVTCn5dsDHANhx9FH/am9Po5fHi6gMeXvxwes3qGhsHlxftdgI7p4JaraBcTH67tikbugExC9j8Cw39QnZc40sy6YjuvIF8p9QAOV/TV8x6NlxnwL7dWxt6p4d+PXl8KWYQ2VLpz3glfubMqrtlPF3M0C+vTS8ylE2Cy8lrRuq/5JJ45W0Aq6IUKrgRqU/xas/sX/xhim60v2Vd4maDrTRimb8gMfg/dXap4WvQ6mb3czos69MT7ILSCOr10ZbW9PqpFWNV5OQv1eOIXUzSin8jbhR2PLCt3HxhVlrmmd2Q6m2sb7tBliwCiXFhkmlWohOeX77M6/3vV+ewE6szwX3JAf+3euIcmzNRNVbG6iFyDZ5h5WG7D2R1mndUKwST3F67HZ2iHkQlFqOYEoE/K6yIwOWP97K/NRFqj6NH+LNQAIcWxnpYwXxEqtzcTsWPY38pQLHadHasFHMxmPOlJFigJH1KyneJle8YUFkTig8Vy+8a4g4wHJp60IVdcKpF8Jud5TREruBtfoFJFrn/FQ9Aiw6UGJ+lDAmvjAtngMvmesCgjpHnPk6SyKRVInwcnMBkNU6586hR+ByyA3L0Dm3gSxX9T74OZzQyBCgqlptyQyQQ3qOVUIYjJgX5PcL6G24w=="
    
    try:
        data = decrypt_n8n_data(encrypted_data, N8N_ENCRYPTION_KEY)
        print("✅ Sikeres visszafejtés!")
        print(json.dumps(data, indent=2)[:500])
        test_calendar_access(data)
    except Exception as e:
        print(f"❌ Hiba: {e}")
        import traceback
        traceback.print_exc()
