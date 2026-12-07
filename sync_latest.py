import io
import os
import shutil
import urllib.request
import zipfile

url = "https://github.com/alex00153/opti_demo/archive/refs/heads/main.zip"
print(f"Downloading latest repo from {url}...")
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(req, timeout=30) as resp:
    data = resp.read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall("opti_demo_repo")
print("Successfully extracted to opti_demo_repo/opti_demo-main")
