import os
import re
import json
import datetime
import requests
import xml.etree.ElementTree as ET
from urllib import parse

import scienceon_crypto

def load_secrets():
    secrets = {}
    with open("secrets.txt", "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"): continue
            if "=" in line:
                k, v = line.split("=", 1)
                secrets[k.strip()] = v.strip()
    return secrets

def get_token():
    secrets = load_secrets()
    mac = secrets.get('SCIENCEON_MAC_ADDRESS')
    client_id = secrets.get('SCIENCEON_CLIENT_ID')
    key = secrets.get('SCIENCEON_API_KEY')
    time_str = ''.join(re.findall(r'\d', datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    plain_txt = json.dumps({'datetime': time_str, 'mac_address': mac}).replace(' ', '')
    encrypted_txt = scienceon_crypto.encrypt_accounts(plain_txt, key)

    url = f"https://apigateway.kisti.re.kr/tokenrequest.do?client_id={client_id}&accounts={encrypted_txt}"
    res = requests.get(url, timeout=10)
    data = json.loads(res.text)
    return client_id, data.get("access_token")

def search_article(query):
    client_id, token = get_token()
    enc_query = parse.quote(json.dumps({"BI": query}))
    url = f"https://apigateway.kisti.re.kr/openapicall.do?client_id={client_id}&token={token}&version=1.0&action=search&target=ARTI&searchQuery={enc_query}"
    res = requests.get(url, timeout=20)
    with open("scienceon_arti.xml", "w", encoding="utf-8") as f:
        f.write(res.text)
    print(f"Saved {len(res.text)} chars to scienceon_arti.xml")

if __name__ == "__main__":
    search_article("migraine")
