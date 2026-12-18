"""python scripts/fetch_one.py <repo> <dest> [patterns...] : resumable download with retries"""
import os, sys, time
os.environ["HF_HUB_DOWNLOAD_TIMEOUT"] = "180"
from huggingface_hub import snapshot_download
repo, dst, pats = sys.argv[1], sys.argv[2], (sys.argv[3:] or None)
for i in range(60):
    try:
        snapshot_download(repo, local_dir=dst, allow_patterns=pats, max_workers=2); print("FETCH_OK", repo, flush=True); break
    except Exception as e:
        print("retry", i, str(e)[:100], flush=True); time.sleep(5)
