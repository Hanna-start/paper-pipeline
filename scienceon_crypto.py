"""ScienceON (KISTI) token-request crypto.

KISTI's token endpoint expects the `accounts` field encrypted with a fixed
scheme: AES-256-CBC, a fixed IV, PKCS7 padding, urlsafe base64. This mirrors
KISTI's official sample (`reference/scienceon_sample/0.토큰 발급/AES256Util.py`) byte-for-byte
so the server can decrypt it — only the stray debug print, the Korean-path
`sys.path` import, and the missing key-length check are dropped.

Do NOT change the algorithm or IV: token issuance would silently break.
"""
import base64

_IV = b"jvHJ1EFA0IXBrxxz"  # KISTI-fixed IV (per official sample)
_BLOCK = 16


def encrypt_accounts(plain_txt, key):
    """Return the urlsafe-base64 AES-256-CBC ciphertext KISTI expects."""
    # Lazy import so the other sources still work if pycryptodome is absent.
    from Crypto.Cipher import AES  # pip install pycryptodome
    key_b = key.encode("utf-8")
    if len(key_b) != 32:
        raise ValueError(f"SCIENCEON_API_KEY must be 32 bytes for AES-256 (got {len(key_b)})")
    data = plain_txt.encode("utf-8")
    pad = _BLOCK - (len(data) % _BLOCK)
    data += bytes([pad]) * pad  # PKCS7
    cipher = AES.new(key_b, AES.MODE_CBC, _IV)
    return base64.urlsafe_b64encode(cipher.encrypt(data)).decode("utf-8")
