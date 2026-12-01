#!/usr/bin/env python3
import base64
import json
import plistlib
import shutil
import time
from pathlib import Path

ROOT = Path("/Users/local-user/Library/Containers/cn.com.10jqka.macstockPro/Data")
CLOUD = ROOT / "Documents/cloud_store/blockstock_000000000/public"
BLOCK_DIR = ROOT / "Documents/BlockUpdate"
OUT_DIR = Path("/Users/local-user/Documents/金融/outputs")

SPECIAL_KEYS = {
    "U3RvY2tHcm91cENvbW1vbg==",
    "bWF4VmVyc2lvbg==",
    "cGNfY29tbW9uLmluaQ==",
    "cGNfY29tbW9uLmluaS5zd3RtcA==",
    "dXNlcmlk",
}


def read_varint(buf, i):
    value = 0
    shift = 0
    while True:
        c = buf[i]
        i += 1
        value |= (c & 0x7F) << shift
        if c < 128:
            return value, i
        shift += 7


def write_varint(value):
    out = bytearray()
    while True:
        c = value & 0x7F
        value >>= 7
        if value:
            out.append(c | 0x80)
        else:
            out.append(c)
            return bytes(out)


def parse_proto(buf):
    i = 0
    fields = []
    while i < len(buf):
        tag = buf[i]
        i += 1
        field = tag >> 3
        wire = tag & 7
        if wire == 2:
            n, i = read_varint(buf, i)
            fields.append((field, buf[i : i + n]))
            i += n
        elif wire == 0:
            value, i = read_varint(buf, i)
            fields.append((field, value))
        else:
            break
    return fields


def make_len_field(field, data):
    return bytes([(field << 3) | 2]) + write_varint(len(data)) + data


def make_group_value(name, stocks):
    name_blob = base64.b64encode(name.encode("gbk"))
    codes = "|".join(code for code, _ in stocks) + "|"
    markets = "|".join(str(market) for _, market in stocks) + "|"
    stock_blob = f"{codes},{markets}".encode("ascii")
    return make_len_field(1, name_blob) + make_len_field(2, b"") + make_len_field(3, stock_blob)


def make_id_blob(group_id):
    return b"\x08" + write_varint(group_id)


def key_for_id(group_id):
    return base64.b64encode(make_id_blob(group_id)).decode("ascii")


def decode_name(raw):
    try:
        decoded = base64.b64decode(raw + b"===")
        return decoded.decode("gbk")
    except Exception:
        return ""


def normalize_market(code, market):
    if code.startswith("6"):
        return "17"
    if code.startswith(("0", "2", "3")):
        return "33"
    return str(market)


def parse_group_file(path):
    obj = plistlib.load(open(path, "rb"))
    id_blob = obj["$objects"][2]
    fields = parse_proto(id_blob)
    group_id = fields[0][1] if fields else None
    value = unwrap_data(obj["$objects"][3])
    name = ""
    stocks = []
    for field, val in parse_proto(value):
        if field == 1 and isinstance(val, bytes):
            name = decode_name(val)
        if field == 3 and isinstance(val, bytes):
            try:
                left, right = val.decode("ascii").split(",", 1)
                codes = [x for x in left.split("|") if x]
                markets = [x for x in right.split("|") if x]
                stocks = list(zip(codes, markets))
            except ValueError:
                stocks = []
    return obj, group_id, name, stocks


def parse_order_file():
    p = CLOUD / "blockstock_000000000__public__CAA=.dat"
    obj = plistlib.load(open(p, "rb"))
    value = unwrap_data(obj["$objects"][3])
    order = []
    for field, val in parse_proto(value):
        if field == 1 and isinstance(val, bytes):
            order = [int(x, 16) for x in val.decode("ascii").split(",") if x]
    return p, obj, order


def unwrap_data(value):
    if isinstance(value, dict) and "NS.data" in value:
        return value["NS.data"]
    return value


def wrap_like(current, data):
    if isinstance(current, dict) and "NS.data" in current:
        current["NS.data"] = data
        return current
    return data


def write_order_file(path, obj, order):
    payload = ",".join(f"{x:x}" for x in order)
    obj["$objects"][3] = wrap_like(obj["$objects"][3], make_len_field(1, payload.encode("ascii")))
    if isinstance(obj["$objects"][1], dict):
        obj["$objects"][1]["self.version"] = int(obj["$objects"][1].get("self.version", 0)) + 1
    plistlib.dump(obj, open(path, "wb"), fmt=plistlib.FMT_BINARY)


def key_for_pc_common(group_id):
    return f"{group_id:06X}"


def format_pc_common_stocks(stocks):
    return "".join(f"{market}:{code}," for code, market in stocks)


def replace_ini_section(text, section, updates):
    marker = f"[{section}]"
    lines = text.splitlines()
    out = []
    i = 0
    found = False
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        if line.strip() != marker:
            continue
        found = True
        pending = dict(updates)
        while i < len(lines) and not (lines[i].startswith("[") and lines[i].endswith("]")):
            current = lines[i]
            if "=" in current:
                key = current.split("=", 1)[0].strip()
                if key in pending:
                    out.append(f"{key}={pending.pop(key)}")
                    i += 1
                    continue
            out.append(current)
            i += 1
        for key in sorted(pending):
            out.append(f"{key}={pending[key]}")
        continue
    if not found:
        if out and out[-1] != "":
            out.append("")
        out.append(marker)
        for key in sorted(updates):
            out.append(f"{key}={updates[key]}")
    return "\r\n".join(out) + "\r\n"


def update_pc_common(group_items, version):
    path = CLOUD / "blockstock_000000000__public__cGNfY29tbW9uLmluaQ==.dat"
    obj = plistlib.load(open(path, "rb"))
    text = unwrap_data(obj["$objects"][3]).decode("gbk", "ignore")
    code_updates = {
        key_for_pc_common(item["id"]): format_pc_common_stocks(item["stocks"])
        for item in group_items
        if item["stocks"]
    }
    version_updates = {key: str(version) for key in code_updates}
    text = replace_ini_section(text, "index_code", code_updates)
    text = replace_ini_section(text, "index_code_version", version_updates)
    obj["$objects"][3] = wrap_like(obj["$objects"][3], text.encode("gbk", "ignore"))
    if isinstance(obj["$objects"][1], dict):
        obj["$objects"][1]["self.version"] = version
    plistlib.dump(obj, open(path, "wb"), fmt=plistlib.FMT_BINARY)

    swtmp = CLOUD / "blockstock_000000000__public__cGNfY29tbW9uLmluaS5zd3RtcA==.dat"
    if swtmp.exists():
        swtmp_obj = plistlib.load(open(swtmp, "rb"))
        swtmp_obj["$objects"][3] = wrap_like(swtmp_obj["$objects"][3], b"")
        if isinstance(swtmp_obj["$objects"][1], dict):
            swtmp_obj["$objects"][1]["self.version"] = version
        plistlib.dump(swtmp_obj, open(swtmp, "wb"), fmt=plistlib.FMT_BINARY)


def bump_global_version(step=100):
    path = CLOUD / "blockstock_000000000__public__bWF4VmVyc2lvbg==.dat"
    obj = plistlib.load(open(path, "rb"))
    try:
        current = int(obj["$objects"][1])
    except Exception:
        current = int(time.time())
    new_version = current + step
    obj["$objects"][1] = str(new_version)
    plistlib.dump(obj, open(path, "wb"), fmt=plistlib.FMT_BINARY)
    common = CLOUD / "blockstock_000000000__public__U3RvY2tHcm91cENvbW1vbg==.dat"
    if common.exists():
        common_obj = plistlib.load(open(common, "rb"))
        if isinstance(common_obj["$objects"][1], dict):
            common_obj["$objects"][1]["self.version"] = new_version
        plistlib.dump(common_obj, open(common, "wb"), fmt=plistlib.FMT_BINARY)
    return new_version


def load_existing_groups():
    groups = {}
    by_name = {}
    max_id = 0
    template = None
    for path in sorted(CLOUD.glob("blockstock_000000000__public__*.dat")):
        key = path.name.split("__public__")[-1].removesuffix(".dat")
        if key in SPECIAL_KEYS or key == "CAA=":
            continue
        try:
            obj, group_id, name, stocks = parse_group_file(path)
        except Exception:
            continue
        if group_id is None:
            continue
        max_id = max(max_id, group_id)
        if name:
            item = {"path": path, "obj": obj, "id": group_id, "stocks": stocks}
            if name not in groups or group_id < groups[name]["id"]:
                groups[name] = item
            by_name.setdefault(name, []).append(item)
            if (template is None and stocks) or (stocks and not isinstance(template["$objects"][3], dict) and isinstance(obj["$objects"][3], dict)):
                template = obj
    if template is None:
        raise RuntimeError("No usable group template found")
    return groups, max_id, template


def load_all_group_items():
    items = []
    for path in sorted(CLOUD.glob("blockstock_000000000__public__*.dat")):
        key = path.name.split("__public__")[-1].removesuffix(".dat")
        if key in SPECIAL_KEYS or key == "CAA=":
            continue
        try:
            obj, group_id, name, stocks = parse_group_file(path)
        except Exception:
            continue
        if group_id is not None and name:
            items.append({"path": path, "obj": obj, "id": group_id, "name": name, "stocks": stocks})
    return items


def load_block_members():
    names = {}
    members = {}
    for path in BLOCK_DIR.glob("block_*.ini"):
        text = path.read_bytes().decode("gbk", "ignore")
        section = None
        for line in text.splitlines():
            if not line or line.startswith(";"):
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line.strip("[]")
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if section == "BLOCK_NAME_MAP_TABLE":
                names.setdefault(key, value)
            elif ":" in value and "," in value:
                stocks = []
                for item in value.split(","):
                    if ":" not in item:
                        continue
                    market, code = item.split(":", 1)
                    code = code.strip()
                    if len(code) == 6 and code[0] in "023689":
                        stocks.append((code, normalize_market(code, market.strip())))
                if stocks:
                    members.setdefault(key, stocks)
    by_name = {}
    for key, name in names.items():
        if key in members:
            by_name[name] = members[key]
    return names, members, by_name


def uniq(stocks, limit=18):
    seen = set()
    out = []
    for code, market in stocks:
        if code in seen:
            continue
        seen.add(code)
        out.append((code, str(market)))
        if len(out) >= limit:
            break
    return out


def get_block(by_name, name, limit=18):
    return uniq(by_name.get(name, []), limit)


def manual(codes):
    return [(code, "17" if code.startswith("6") else "33") for code in codes]


def build_targets(by_name):
    return {
        "锅锅": manual(["002032", "002242", "002705", "603868", "603486", "300824"]),
        "先进封装": get_block(by_name, "先进封装"),
        "光通信CPO": get_block(by_name, "共封装光学(CPO)"),
        "MLCC": manual(["000636", "300408", "603678", "300726", "603989", "600563", "002484", "688678"]),
        "特斯拉机器人": uniq(get_block(by_name, "特斯拉概念", 10) + get_block(by_name, "人形机器人", 10), 18),
        "硅电容器": manual(["000636", "603678", "300726", "300408", "600563", "603989", "002484", "002138"]),
        "硅": uniq(get_block(by_name, "硅能源", 12) + get_block(by_name, "有机硅概念", 8), 18),
        "芯片": get_block(by_name, "芯片概念"),
        "半导体": uniq(
            get_block(by_name, "第三代半导体", 10)
            + get_block(by_name, "半导体材料", 6)
            + get_block(by_name, "半导体设备", 6),
            18,
        ),
        "电子布": manual(["603256", "600183", "002636", "600176", "600585", "002080", "300196", "002953"]),
        "PCB": get_block(by_name, "PCB概念"),
        "Space火箭": get_block(by_name, "商业航天"),
        "半导体ABM": get_block(by_name, "半导体设备"),
        "功率半导体": manual(["600460", "002371", "300623", "605111", "688396", "688261", "688711", "688072", "300373", "002049"]),
        "医药": get_block(by_name, "医药医疗") or get_block(by_name, "医药商业"),
        "电力设备": manual(["300124", "601727", "600875", "300274", "002459", "002129", "002074", "600406", "601012", "688223"]),
        "算电协同": uniq(get_block(by_name, "东数西算(算力)", 12) + get_block(by_name, "同花顺算力主题精选", 8), 18),
        "商业航天": get_block(by_name, "商业航天"),
        "锂矿": manual(["002466", "002460", "000792", "002240", "002756", "002192", "300390", "603799", "600338", "000762"]),
        "化工行业": get_block(by_name, "石油、化学、塑胶塑料") or get_block(by_name, "有机硅概念"),
        "存储芯片": get_block(by_name, "存储芯片"),
        "光纤": get_block(by_name, "光纤概念"),
        "算力": uniq(get_block(by_name, "同花顺算力主题精选", 10) + get_block(by_name, "算力租赁", 10), 18),
        "AI应用": get_block(by_name, "AI应用"),
        "发电设备燃机": uniq(get_block(by_name, "电力设备", 10) + get_block(by_name, "燃料电池", 8), 18),
        "储能": get_block(by_name, "储能"),
        "煤炭": get_block(by_name, "煤炭概念"),
        "668": manual(["300756", "002645"]),
        "可控核聚变": get_block(by_name, "可控核聚变"),
        "磷化工新材料": get_block(by_name, "磷化工"),
        "海南": get_block(by_name, "海南自贸区") or get_block(by_name, "海南"),
        "稀土": get_block(by_name, "稀土永磁"),
        "有色": get_block(by_name, "有色金属") or manual(["600362", "601600", "000807", "000878", "603993", "601899"]),
        "北证50": get_block(by_name, "北证50"),
        "电解液": manual(["002709", "002407", "002812", "300037", "300568", "603026", "002759", "300073", "600110"]),
        "石油": uniq(get_block(by_name, "石油加工", 12) + manual(["601857", "600028", "600938", "600339", "600256", "000554"]), 18),
        "苹果产业链": get_block(by_name, "苹果概念"),
        "祖国统一": uniq(get_block(by_name, "统一大市场", 8) + manual(["000592", "000905", "600802", "600033", "600153", "000632"]), 18),
        "光纤通信": get_block(by_name, "光纤概念"),
        "固态电池": get_block(by_name, "固态电池"),
        "黄金": get_block(by_name, "黄金概念"),
        "铜": manual(["600362", "000878", "000630", "601168", "603993", "601212", "000737", "002171", "600711", "601609"]),
        "维生素A": get_block(by_name, "维生素"),
        "AI军工五代机": manual(["688066", "688568", "300474", "300101", "002179", "600760", "600893", "600118", "002151", "300034"]),
        "互联网金融证券": get_block(by_name, "互联网金融"),
        "国产EDA": manual(["301269", "688521", "688206", "688515", "688031", "300671", "300223", "688107"]),
        "中国电科卫星": manual(["600562", "600990", "600850", "600877", "002368", "002415", "600118", "002544"]),
        "航天AI应用": manual(["688066", "688568", "300455", "300101", "000547", "000901", "600118", "002405"]),
        "脑机接口": get_block(by_name, "脑机接口"),
        "消费电子": get_block(by_name, "消费电子概念"),
        "自动驾驶": manual(["002920", "002906", "300496", "300458", "601689", "603197", "002405", "002456", "300098", "688326"]),
        "AI手机概念": get_block(by_name, "AI手机"),
        "谷歌交换机概念": manual(["300308", "300502", "300394", "000938", "301165", "688205", "300570", "002281", "300548"]),
        "量子科技": get_block(by_name, "量子科技"),
        "数字货币": get_block(by_name, "数字货币"),
    }


def write_group(existing, template, group_id, name, stocks):
    obj = plistlib.loads(plistlib.dumps(template, fmt=plistlib.FMT_BINARY))
    obj["$objects"][2] = make_id_blob(group_id)
    obj["$objects"][3] = wrap_like(obj["$objects"][3], make_group_value(name, stocks))
    if isinstance(obj["$objects"][1], dict):
        obj["$objects"][1]["self.ID"] = plistlib.UID(2)
        obj["$objects"][1]["self.value"] = plistlib.UID(3)
        # The Mac client-created visible groups use version 0. Keeping target
        # groups in that shape makes them less likely to be ignored by the UI.
        obj["$objects"][1]["self.version"] = 0
    path = CLOUD / f"blockstock_000000000__public__{key_for_id(group_id)}.dat"
    plistlib.dump(obj, open(path, "wb"), fmt=plistlib.FMT_BINARY)
    existing[name] = {"path": path, "obj": obj, "id": group_id, "stocks": stocks}
    return path


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    backup = OUT_DIR / f"ths_blockstock_backup_{time.strftime('%Y%m%d_%H%M%S')}"
    shutil.copytree(CLOUD.parent, backup)

    existing, max_id, template = load_existing_groups()
    order_path, order_obj, order = parse_order_file()
    # If the same group name exists more than once, the Mac client displays the
    # id present in CAA. Prefer that item so stock writes land in the visible UI
    # group instead of an older hidden duplicate.
    for item in load_all_group_items():
        if item["id"] in set(order):
            existing[item["name"]] = {"path": item["path"], "obj": item["obj"], "id": item["id"], "stocks": item["stocks"]}
    _, _, by_name = load_block_members()
    targets = build_targets(by_name)

    visible_preferred_ids = {
        "锅锅": 0x14D,
        "先进封装": 0x24,
        "光通信CPO": 0x27,
        "MLCC": 0x2A,
        "商业航天": 0x25,
        "半导体ABM": 0xF0,
        "668": 0x181,
        "脑机接口": 0x134,
    }
    used_ids = {
        0x133,
        0x14D,
        0x24,
        0x27,
        0x2A,
        0x25,
        0xF0,
        0x181,
        0x134,
        0x138,
        0x139,
        0x23,
        0x12E,
        0x137,
        0x135,
        0x13D,
        0x29,
        0x26,
    }
    low_id_pool = (gid for gid in range(0x2A, 0x130) if gid not in used_ids)
    manifest = []
    target_ids = []
    for name, stocks in targets.items():
        stocks = uniq(stocks, 18)
        if not stocks:
            continue
        preferred_id = visible_preferred_ids.get(name)
        if preferred_id is None and name in existing and existing[name]["id"] < 0x130:
            preferred_id = existing[name]["id"]
        if preferred_id is not None:
            gid = preferred_id
            merged = uniq(existing.get(name, {"stocks": []})["stocks"] + stocks, 24)
            write_group(existing, template, gid, name, merged)
        elif name in existing and existing[name]["id"] < 0x130:
            merged = uniq(existing[name]["stocks"] + stocks, 24)
            write_group(existing, template, existing[name]["id"], name, merged)
            gid = existing[name]["id"]
        else:
            gid = next(low_id_pool)
            write_group(existing, template, gid, name, stocks)
            order.append(gid)
        target_ids.append(gid)
        manifest.append({"group": name, "id": gid, "id_hex": f"{gid:X}", "count": len(existing[name]["stocks"]), "stocks": existing[name]["stocks"]})

    # Put the image-derived theme groups right after the built-in first group so
    # they are visible immediately in the horizontal self-select strip.
    first = order[:1]
    tail = [gid for gid in order[1:] if gid not in set(target_ids)]
    order = first + target_ids + tail

    # Deduplicate while preserving order.
    seen = set()
    final_order = []
    for gid in order:
        if gid not in seen:
            seen.add(gid)
            final_order.append(gid)
    write_order_file(order_path, order_obj, final_order)
    version = bump_global_version()
    update_pc_common(manifest, version)

    report = OUT_DIR / "ths_image_groups_manifest.json"
    report.write_text(json.dumps({"backup": str(backup), "groups": manifest}, ensure_ascii=False, indent=2), encoding="utf-8")

    md = OUT_DIR / "ths_image_groups_manifest.md"
    lines = [f"# 同花顺图片分组导入清单", "", f"备份目录：`{backup}`", ""]
    for item in manifest:
        stocks = "、".join(code for code, _ in item["stocks"])
        lines.append(f"- {item['group']}（{item['count']}只）：{stocks}")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"backup": str(backup), "report": str(report), "markdown": str(md), "groups": len(manifest)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
