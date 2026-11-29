"""Start the Kestrel API server."""
import sys
import subprocess
sys.path.insert(0, r'src')

# Start the server process
proc = subprocess.Popen(
    [sys.executable, '-c', 
     f'import sys; sys.path.insert(0, "src"); from kestrel.cli import main; main()" serve'],
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    cwd=r'C:\Users\nkema\OneDrive\Desktop\Kestrel-2026'
)

print(f"Server PID: {proc.pid}")
print("Server starting... (wait a few seconds)")
import time
time.sleep(3)

# Test if server is up
import urllib.request
try:
    resp = urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=5)
    print(f"Server is up! Response: {resp.read().decode()}")
except Exception as e:
    print(f"Server not responding: {e}")
    print("Server stderr:", proc.stderr.read().decode()[:500])