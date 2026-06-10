import tempfile
from pathlib import Path


async def save_upload(upload_file) -> Path:
    suffix = Path(upload_file.filename or "upload.xlsx").suffix
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    content = await upload_file.read()
    tmp.write(content)
    tmp.close()
    return Path(tmp.name)
