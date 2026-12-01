#!/usr/bin/env python3
import plistlib
import sqlite3
from pathlib import Path


ROOT = Path("/Users/local-user/Library/Containers/cn.com.10jqka.macstockPro/Data")
CLOUD = ROOT / "Documents/cloud_store/blockstock_000000000/public"
CACHE_DIR = ROOT / "Library/Caches/cn.com.10jqka.macstockPro"
CACHE_DB = CACHE_DIR / "Cache.db"
FS_CACHE = CACHE_DIR / "fsCachedData"


def write_varint(value):
    out = bytearray()
    while True:
        c = value & 0x7F
        value >>= 7
        out.append(c | 0x80 if value else c)
        if not value:
            return bytes(out)


def len_field(field, data):
    return bytes([(field << 3) | 2]) + write_varint(len(data)) + data


def int_field(field, value):
    return bytes([(field << 3) | 0]) + write_varint(int(value))


def unwrap_data(value):
    if isinstance(value, dict) and "NS.data" in value:
        return value["NS.data"]
    return value


def load_max_version():
    path = CLOUD / "blockstock_000000000__public__bWF4VmVyc2lvbg==.dat"
    try:
        obj = plistlib.load(open(path, "rb"))
        return int(obj["$objects"][1])
    except Exception:
        return 0


def load_entity_files():
    files = []
    for path in sorted(CLOUD.glob("blockstock_000000000__public__*.dat")):
        try:
            obj = plistlib.load(open(path, "rb"))
        except Exception:
            continue
        objects = obj.get("$objects") if isinstance(obj, dict) else None
        if not objects or len(objects) < 4 or not isinstance(objects[1], dict):
            continue
        entity_id = objects[2]
        value = unwrap_data(objects[3])
        if not isinstance(entity_id, bytes) or not isinstance(value, bytes):
            continue
        version = int(objects[1].get("self.version", 0) or 0)
        entity = len_field(1, entity_id) + int_field(2, version) + len_field(3, value)
        files.append(entity)
    return files


def build_download_response(version, files):
    payload = bytearray()
    payload += int_field(1, 0)
    payload += int_field(2, version)
    for entity in files:
        payload += len_field(3, entity)
    return bytes(payload)


def latest_blockstock_cache_file():
    conn = sqlite3.connect(CACHE_DB)
    row = conn.execute(
        """
        select d.receiver_data
        from cfurl_cache_response r
        join cfurl_cache_receiver_data d on r.entry_ID = d.entry_ID
        where r.request_key like '%multiStorage%appname=blockstock%'
          and d.isDataOnFS = 1
        order by r.entry_ID desc
        limit 1
        """
    ).fetchone()
    if not row:
        raise RuntimeError("No file-backed blockstock cache row found")
    name = row[0].decode("ascii") if isinstance(row[0], bytes) else row[0]
    return FS_CACHE / name


def main():
    version = load_max_version()
    files = load_entity_files()
    response = build_download_response(version, files)
    target = latest_blockstock_cache_file()
    backup = target.with_name(target.name + ".bak")
    if target.exists() and not backup.exists():
        backup.write_bytes(target.read_bytes())
    target.write_bytes(response)
    print(
        {
            "cache": str(target),
            "backup": str(backup),
            "version": version,
            "files": len(files),
            "bytes": len(response),
            "has_mlcc": b"000636|300408|603678|300726" in response,
        }
    )


if __name__ == "__main__":
    main()
