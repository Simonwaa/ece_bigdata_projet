"""List the project files on S3 (evidence screenshots). Usage: python src/list_s3.py [raw|processed|final]"""
import sys

from s3_utils import PREFIX, get_fs, print_context

layer = sys.argv[1] if len(sys.argv) > 1 else ""
path = f"{PREFIX}/{layer}".rstrip("/")
print_context(f"S3 listing {path}")
fs = get_fs()
for name, info in sorted(fs.find(path, detail=True).items()):
    print(f"{info['size']:>12,} B  {info.get('LastModified', '')}  s3://{name}")
