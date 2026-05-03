import sqlite3, json, base64, os
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.backends import default_backend

# 1. 之前获取到的 Keychain 密码
password = b"OkVjG8nAXyEogjLaCAxtiw=="
salt = b"saltysalt"
iterations = 1003

kdf = PBKDF2HMAC(
    algorithm=hashes.SHA1(),
    length=16,
    salt=salt,
    iterations=iterations,
    backend=default_backend()
)
key = kdf.derive(password)

db_path = os.path.expanduser('~/Library/Application Support/Antigravity/User/globalStorage/state.vscdb')
conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)

# 2. 读取所有的 secret
rows = conn.execute("SELECT key, value FROM ItemTable WHERE key LIKE 'secret://%'").fetchall()
found = False

for k, v in rows:
    try:
        data = json.loads(v)
        if 'data' in data and data['type'] == 'Buffer':
            encrypted = bytes(data['data'])
            if encrypted.startswith(b'v10'):
                ciphertext = encrypted[3:]
                iv = b' ' * 16
                cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
                decryptor = cipher.decryptor()
                decrypted = decryptor.update(ciphertext) + decryptor.finalize()
                
                # 去除 PKCS7 padding
                pad_len = decrypted[-1]
                decrypted = decrypted[:-pad_len]
                
                try:
                    text = decrypted.decode('utf-8')
                    if '1//' in text:
                        print(f"=== 成功找到 Token！ ===")
                        # parse JSON if it is JSON
                        try:
                            parsed = json.loads(text)
                            print(json.dumps(parsed, indent=2, ensure_ascii=False))
                        except:
                            print(text)
                        found = True
                except:
                    pass
    except Exception as e:
        pass

conn.close()
if not found:
    print("没有找到加密的 Token")
