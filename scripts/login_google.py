"""Dedicated standalone OAuth2 login script for HTD SEO Command Center.
Avoids Streamlit blocking / rerun conflicts by running as an independent process.
"""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

# Ensure UTF-8 output on Windows console
if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from connectors.google_oauth import READONLY_SCOPES, EncryptedTokenStore, GOOGLE_TOKEN_URI
from google_auth_oauthlib.flow import InstalledAppFlow

def main():
    print("=" * 70)
    print("  KICH HOAT XAC THUC GOOGLE OAUTH2 (GSC & GA4 READ-ONLY)")
    print("=" * 70)
    
    client_secrets = BASE_DIR / "secrets" / "google_client_secret.json"
    if not client_secrets.exists():
        print(f"\n[LOI] Khong tim thay: {client_secrets}")
        sys.exit(1)
        
    flow = InstalledAppFlow.from_client_secrets_file(
        str(client_secrets),
        scopes=READONLY_SCOPES,
    )
    
    auth_url_holder = []
    
    def _open_browser_thread():
        for _ in range(50):
            time.sleep(0.1)
            if hasattr(flow, "redirect_uri") and flow.redirect_uri:
                break
        try:
            auth_url, _ = flow.authorization_url(access_type="offline", prompt="consent")
            auth_url_holder.append(auth_url)
            print("\n>>> LINK DANG NHAP GOOGLE:")
            print(auth_url)
            print("\nDang mo trinh duyet Chrome/Edge...")
            if sys.platform.startswith("win"):
                subprocess.Popen(f'start "" "{auth_url}"', shell=True)
            else:
                import webbrowser
                webbrowser.open(auth_url)
        except Exception as err:
            print(f"[Canh bao] Khong the tu mo trinh duyet: {err}")

    t = threading.Thread(target=_open_browser_thread, daemon=True)
    t.start()
    
    print("\nDang khoi tao cong tiep nhan OAuth tren localhost...")
    creds = flow.run_local_server(
        port=0,
        access_type="offline",
        prompt="consent",
        open_browser=False, # Use our non-blocking thread opener
        success_message="Xac thuc thanh cong! Ban co the dong tab nay va quay lai Command Center."
    )
    
    token_payload = {
        "access_token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri or GOOGLE_TOKEN_URI,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": list(creds.scopes or READONLY_SCOPES),
        "expiry": creds.expiry.isoformat() if creds.expiry else "",
    }
    
    store = EncryptedTokenStore(
        token_path=BASE_DIR / "secrets" / "google_oauth_token.enc",
        auto_generate_local_key_if_missing=False,
    )
    store.save_token(token_payload)
    
    print("\n" + "=" * 70)
    print(">>> XAC THUC THANH CONG! <<<")
    print("Token da duoc ma hoa Fernet va luu an toan tai:")
    print(f"  {BASE_DIR / 'secrets' / 'google_oauth_token.enc'}")
    print("\nBay gio ban co the quay lai trinh duyet Streamlit (http://127.0.0.1:8501)")
    print("va bam 'Kiem tra ket noi'.")
    print("=" * 70)

if __name__ == "__main__":
    main()
