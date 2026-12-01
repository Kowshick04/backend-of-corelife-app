import requests
import json
import sys

KEYCLOAK_URL = "http://127.0.0.1:8080"
ADMIN_USER = "kc_admin"
ADMIN_PASS = "rT3pM4lPnzmkTKer6fgl1u25J5gxjLEG"

print(f"Connecting to Keycloak Admin API at {KEYCLOAK_URL}...")

# 1. Get Admin Access Token
token_url = f"{KEYCLOAK_URL}/realms/master/protocol/openid-connect/token"
payload = {
    "client_id": "admin-cli",
    "username": ADMIN_USER,
    "password": ADMIN_PASS,
    "grant_type": "password"
}

try:
    resp = requests.post(token_url, data=payload, timeout=10)
    if resp.status_code != 200:
        print(f"Failed to get admin token: HTTP {resp.status_code}")
        print(resp.text)
        sys.exit(1)
    
    admin_token = resp.json()["access_token"]
    print("Successfully obtained Keycloak Admin token.")
    
    headers = {
        "Authorization": f"Bearer {admin_token}",
        "Content-Type": "application/json"
    }
    
    # 2. Check if lokmangal-realm already exists
    realms_url = f"{KEYCLOAK_URL}/admin/realms"
    existing_realms = requests.get(realms_url, headers=headers).json()
    realm_names = [r["realm"] for r in existing_realms]
    print(f"Existing Realms: {realm_names}")
    
    # 3. Load Realm Config
    with open(r"e:\Lokmangal app v1\docker\keycloak-realm\lokmangal-realm.json", "r") as f:
        realm_data = json.load(f)
        
    if "lokmangal-realm" in realm_names:
        print("Realm 'lokmangal-realm' already exists. Updating...")
        update_url = f"{KEYCLOAK_URL}/admin/realms/lokmangal-realm"
        update_resp = requests.put(update_url, headers=headers, json=realm_data)
        print(f"Realm update status: HTTP {update_resp.status_code}")
    else:
        print("Importing new realm 'lokmangal-realm'...")
        create_resp = requests.post(realms_url, headers=headers, json=realm_data)
        if create_resp.status_code in [201, 204]:
            print("Successfully created 'lokmangal-realm'!")
        else:
            print(f"Create response: HTTP {create_resp.status_code}")
            print(create_resp.text)
            
    # Verify realm endpoints
    discovery_url = f"{KEYCLOAK_URL}/realms/lokmangal-realm/.well-known/openid-configuration"
    disc_resp = requests.get(discovery_url)
    if disc_resp.status_code == 200:
        print("\n=== REALM DISCOVERY VERIFIED ===")
        print("Issuer:", disc_resp.json().get("issuer"))
        print("Auth Endpoint:", disc_resp.json().get("authorization_endpoint"))
        print("Token Endpoint:", disc_resp.json().get("token_endpoint"))
        print("JWKS URI:", disc_resp.json().get("jwks_uri"))
    else:
        print(f"Discovery check failed: HTTP {disc_resp.status_code}")

except Exception as e:
    print(f"Error during Keycloak provisioning: {e}")
