import json, urllib.request, ssl, uuid

API = "https://n8n.mindennapai.eu/api/v1/workflows"
KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiI5NTY3MDQ3OS1kNjU2LTRhNWYtYjZmMi04OWUxZmY1NDg5MDYiLCJpc3MiOiJuOG4iLCJhdWQiOiJwdWJsaWMtYXBpIiwianRpIjoiMGQwNmFjNWMtNWQ1Zi00YTNhLWI1MzctYjdlMzVlYmE3YzhlIiwiaWF0IjoxNzc3NjE4NDQxfQ.BRwcWD_JEmQCxepPyZ6Ffz2JqPhmThEZ95iNQ1fyJMU"
ctx = ssl.create_default_context()

def ap(method, path, data=None):
    h = {"X-N8N-API-KEY": KEY, "Content-Type": "application/json"}
    b = json.dumps(data).encode() if data else None
    req = urllib.request.Request(API + path, data=b, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=15) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        print(f"  HTTP {e.code}: {e.read().decode()[:200]}")
        return None

# Delete old
ap("DELETE", "/qDWqsPkOhUAwR0Tk")
ap("DELETE", "/DHgh3bmBPhcsJ9OT")

# Webhook -> Code -> Calendar -> Respond
# Code node passes data through while Calendar keeps input
nodes = [
    {"id": str(uuid.uuid4()), "name": "Webhook", "type": "n8n-nodes-base.webhook",
     "typeVersion": 1, "position": [250, 300],
     "parameters": {"httpMethod": "POST", "path": "progumi-booking", "responseMode": "responseNode", "options": {}},
     "webhookId": "progumi-booking"},
    
    {"id": str(uuid.uuid4()), "name": "Code", "type": "n8n-nodes-base.code",
     "typeVersion": 1, "position": [450, 300],
     "parameters": {
        "language": "javaScript",
        "code": "return items.map(item => ({\n  json: {\n    ...item.json,\n    timeZone: 'Europe/Budapest'\n  }\n}));"
    }},
    
    {"id": str(uuid.uuid4()), "name": "Calendar", "type": "n8n-nodes-base.googleCalendar",
     "typeVersion": 1.3, "position": [650, 200],
     "credentials": {"googleCalendarOAuth2Api": {"id": "8bOiVfFRQDVdvfM8", "name": "Google Calendar account"}},
     "parameters": {
        "operation": "create",
        "calendar": {"__rl": True, "value": "kolesbalazs93@gmail.com", "mode": "list", "cachedResultName": "ProGumi"},
        "start": "={{ $json.start_time }}",
        "end": "={{ $json.end_time }}",
        "additionalFields": {
            "title": "={{ $json.service + ' - ' + $json.customer_name }}",
            "description": "={{ $json.car_brand + ' ' + $json.car_type + ' - ' + $json.customer_phone }}",
            "timeZone": "={{ $json.timeZone }}"
        }
    }},
    
    {"id": str(uuid.uuid4()), "name": "Response", "type": "n8n-nodes-base.respondToWebhook",
     "typeVersion": 1, "position": [650, 400],
     "parameters": {"respondWith": "json", "responseBody": "={{ $json }}"}
    }
]

connections = {
    "Webhook": {"main": [[{"node": "Code", "type": "main", "index": 0}]]},
    "Code": {"main": [[{"node": "Calendar", "type": "main", "index": 0}]]},
    "Calendar": {"main": [[{"node": "Response", "type": "main", "index": 0}]]}
}

wf = ap("POST", "", {"name": "ProGumi Booking Calendar", "nodes": nodes, "connections": connections, "settings": {"executionOrder": "v1"}})
if wf:
    wid = wf.get("id")
    print(f"Created: {wid}")
    ap("POST", f"/{wid}/activate")
    print(f"Active: yes")
    print(f"URL: https://n8n.mindennapai.eu/webhook/progumi-booking")
