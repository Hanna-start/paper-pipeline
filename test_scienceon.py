import os
from pathlib import Path
import traceback

import scienceon_crypto

import datetime
import re
import json
import requests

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

def test_token():
    secrets = load_secrets()
    mac = secrets.get("SCIENCEON_MAC_ADDRESS")
    client_id = secrets.get("SCIENCEON_CLIENT_ID")
    key = secrets.get("SCIENCEON_API_KEY")
    
    if not mac or not client_id or not key or mac == "your_mac_address_here":
        print("FAIL: secrets.txt에 아직 정보가 제대로 입력되지 않았습니다.")
        return

    time_str = ''.join(re.findall(r"\d", datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    plain_txt = json.dumps({"datetime": time_str, "mac_address": mac}).replace(" ", "")
    
    try:
        encrypted_txt = scienceon_crypto.encrypt_accounts(plain_txt, key)
    except Exception as e:
        print(f"FAIL: 암호화 중 오류 발생. 키 길이가 올바른지 확인해주세요 (AES256은 32바이트 필요). 에러: {e}")
        traceback.print_exc()
        return

    target_URL = "https://apigateway.kisti.re.kr/tokenrequest.do?client_id=" + client_id + "&accounts=" + encrypted_txt
    
    try:
        response = requests.get(target_URL, timeout=10)
        print("HTTP Status:", response.status_code)
        print("Response Body:", response.text)
        
        if "access_token" in response.text:
            print("\nSUCCESS: 인증키가 정상적으로 작동하며, 토큰 발급에 성공했습니다!")
        else:
            print("\nFAIL: 서버에서 정상적인 토큰을 반환하지 않았습니다. (클라이언트 ID, MAC 주소, 인증키 확인 요망)")
    except Exception as e:
        print(f"FAIL: API 서버 통신 중 오류: {e}")

if __name__ == "__main__":
    test_token()
