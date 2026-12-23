#!/usr/bin/env python3
"""Parcheador declarativo de firmware para el CMF Watch 3 Pro (p.ej. 1.0.1.77).

Trabaja sobre una imagen AOTA oficial: aplica/revierte parches definidos en
features.json sobre app.bin (dentro del AOTA interno comprimido en TEMP.bin),
recalcula los checksums ACTH y los CRC/checksums de ambos ota.xml, recomprime
TEMP.bin y reconstruye el AOTA externo.

Uso:
    python3 parcheador.py list
    python3 parcheador.py build --image ORIG.bin --disable mygoals --out SALIDA.bin
    python3 parcheador.py verify SALIDA.bin

No usa BLE, no flashea ni lanza procesos: solo lee y genera ficheros de imagen.
"""

import argparse
import hashlib
import json
import lzma
import os
import re
import struct
import sys
import tempfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True  # no ensuciar __pycache__ en repo/tools (congelado)


def _find_repack_tools():
    candidates = []
    env_dir = os.environ.get("CMF_REPO_TOOLS")
    if env_dir:
        candidates.append(Path(env_dir))
    candidates += [
        HERE,
        HERE.parent / "repo" / "tools",
        Path.cwd() / "repo" / "tools",
        Path.cwd().parent / "repo" / "tools",
    ]
    for cand in candidates:
        if (cand / "repack.py").is_file():
            sys.path.insert(0, str(cand))
            return cand
    sys.stderr.write(
        "ERROR: no se encuentra repack.py. "
        "Debe estar junto a este script, o define CMF_REPO_TOOLS con la carpeta que lo contiene.\n"
    )
    raise SystemExit(2)


_find_repack_tools()
from repack import parse_aota, build_aota, lzma_chunks, unlzma, set_xml_partition  # noqa: E402

DEFAULT_FEATURES = HERE / "features.json"
ACTH_MAGIC = b"ACTH"
AOTA_MAGIC = b"AOTA"


class ParcheadorError(Exception):
    """Error controlado con mensaje para el usuario."""


def u32le(b):
    return sum(struct.unpack(f"<{len(b) // 4}I", b[: (len(b) // 4) * 4])) & 0xFFFFFFFF


def parse_hex_bytes(text, what):
    try:
        raw = bytes.fromhex(text)
    except (ValueError, TypeError):
        raise ParcheadorError(f"{what}: valor hexadecimal inválido: {text!r}")
    if not raw:
        raise ParcheadorError(f"{what}: valor hexadecimal vacío")
    return raw


def parse_va(value, what):
    try:
        return int(value, 0) if isinstance(value, str) else int(value)
    except (ValueError, TypeError):
        raise ParcheadorError(f"{what}: dirección VA inválida: {value!r}")


def load_config(path=None):
    """Carga y valida features.json."""
    cfg_path = Path(path) if path else DEFAULT_FEATURES
    if not cfg_path.is_file():
        raise ParcheadorError(f"no existe el fichero de features: {cfg_path}")
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ParcheadorError(f"features.json inválido ({exc})")

    fw = raw.get("firmware")
    if not isinstance(fw, dict):
        raise ParcheadorError("features.json: falta el bloque 'firmware'")
    for key in ("commercial_version", "version_name", "board_name", "base_va"):
        if not fw.get(key):
            raise ParcheadorError(f"features.json: falta firmware.{key}")
    base_va = parse_va(fw["base_va"], "firmware.base_va")
    fw["base_va_int"] = base_va

    feats = raw.get("features")
    if not isinstance(feats, list) or not feats:
        raise ParcheadorError("features.json: 'features' debe ser una lista no vacía")

    seen = set()
    for feat in feats:
        fid = feat.get("id")
        if not fid or not isinstance(fid, str):
            raise ParcheadorError("features.json: hay una feature sin 'id' válido")
        if fid in seen:
            raise ParcheadorError(f"features.json: id de feature duplicado: {fid}")
        seen.add(fid)
        if not feat.get("title"):
            raise ParcheadorError(f"features.json: la feature '{fid}' no tiene 'title'")
        patches = feat.get("patches")
        if feat.get("group") == "apps_menu":
            if not isinstance(feat.get("row"), int):
                raise ParcheadorError(
                    f"features.json: la feature '{fid}' (apps_menu) no tiene 'row' entero"
                )
            if patches is None:
                patches = []
        if not isinstance(patches, list) or (not patches and feat.get("group") != "apps_menu"):
            raise ParcheadorError(f"features.json: la feature '{fid}' no tiene 'patches'")
        norm = []
        for idx, p in enumerate(patches):
            where = f"feature '{fid}' parche #{idx + 1}"
            va = parse_va(p.get("va"), f"{where}.va")
            expect = parse_hex_bytes(p.get("expect"), f"{where}.expect")
            new = parse_hex_bytes(p.get("new"), f"{where}.new")
            if len(expect) != len(new):
                raise ParcheadorError(
                    f"{where}: 'expect' ({len(expect)} B) y 'new' ({len(new)} B) "
                    "deben tener la misma longitud"
                )
            if len(expect) % 2 != 0:
                raise ParcheadorError(f"{where}: los parches deben ser múltiplos de 2 bytes (Thumb)")
            norm.append(
                {
                    "va": va,
                    "offset": va - base_va,
                    "expect": expect,
                    "new": new,
                    "note": p.get("note", ""),
                }
            )
        feat["patches"] = norm
    raw["features"] = feats
    return raw


def feature_map(cfg):
    return {f["id"]: f for f in cfg["features"]}


def check_feature_conflicts(cfg, ids):
    """Aborta si dos features a aplicar pisan la misma VA (parches incompatibles)."""
    fmap = feature_map(cfg)
    grupo = [fid for fid in ids if (fmap.get(fid) or {}).get("group") == "apps_menu"]
    if grupo and "sin_ai_apps" in ids:
        raise ParcheadorError(
            "no se puede combinar 'sin_ai_apps' con las casillas de apps del menú "
            f"({', '.join(sorted(grupo))}): reescriben la misma tabla; desmarca sin_ai_apps"
        )
    vistos = {}
    for fid in ids:
        for p in fmap[fid]["patches"]:
            va = p["va"]
            if va in vistos and vistos[va] != fid:
                raise ParcheadorError(
                    f"las features '{vistos[va]}' y '{fid}' pisan la misma dirección "
                    f"0x{va:08x}: no se pueden combinar, elige una de las dos"
                )
            vistos[va] = fid


def apps_menu_patches(app, cfg, rows):
    """Parches dinámicos para ocultar del menú las filas indicadas de la tabla de apps."""
    meta = cfg.get("apps_menu")
    if not isinstance(meta, dict):
        raise ParcheadorError("features.json: falta el bloque 'apps_menu'")
    base = cfg["firmware"]["base_va_int"]
    n_rows = int(meta["rows"])
    rsize = int(meta["row_size"])
    rows = sorted({int(r) for r in rows})
    for r in rows:
        if not (0 <= r < n_rows):
            raise ParcheadorError(f"apps_menu: fila fuera de rango: {r}")
    if len(rows) >= n_rows:
        raise ParcheadorError("apps_menu: no se pueden ocultar todas las apps")
    tab_va = parse_va(meta["table_va"], "apps_menu.table_va")
    off = tab_va - base
    tab = bytes(app[off:off + n_rows * rsize])
    if len(tab) != n_rows * rsize:
        raise ParcheadorError("apps_menu: la tabla de apps está truncada")
    rws = [tab[i * rsize:(i + 1) * rsize] for i in range(n_rows)]
    visible = [i for i in range(n_rows) if i not in rows]
    hidden = [i for i in range(n_rows) if i in rows]
    new_tab = b"".join(rws[i] for i in visible + hidden)
    patches = [{
        "va": tab_va, "offset": off, "expect": tab, "new": new_tab,
        "note": f"tabla de apps: {len(visible)} visibles; ocultas {rows}",
    }]
    nvis = len(visible)
    for loop in meta["loops"]:
        va = parse_va(loop["va"], "apps_menu.loops.va")
        exp = loop["expect"]
        if len(exp) != 4 or len(bytes.fromhex(exp)) != 2:
            raise ParcheadorError(f"apps_menu: expect inválido en bucle 0x{va:08x}")
        cur = bytes(app[va - base:va - base + 2]).hex()
        if cur != exp:
            raise ParcheadorError(
                f"apps_menu: VA 0x{va:08x} tiene {cur}, se esperaba {exp} "
                "(¿ imagen ya modificada o firmware distinto?)"
            )
        patches.append({
            "va": va, "offset": va - base, "expect": bytes.fromhex(exp),
            "new": bytes.fromhex(f"{nvis:02x}{exp[2:]}"), "note": f"bucle 30 -> {nvis}",
        })
    for gate in meta["gates"]:
        row = int(gate["row"])
        imm = visible.index(row) if row in visible else 0x1F
        for kva, kexp in (("va_circle", "exp_circle"), ("va_list", "exp_list")):
            va = parse_va(gate[kva], "apps_menu.gates.va")
            exp = gate[kexp]
            cur = bytes(app[va - base:va - base + 2]).hex()
            if cur != exp:
                raise ParcheadorError(
                    f"apps_menu: gate VA 0x{va:08x} tiene {cur}, se esperaba {exp}"
                )
            patches.append({
                "va": va, "offset": va - base, "expect": bytes.fromhex(exp),
                "new": bytes.fromhex(f"{imm:02x}{exp[2:]}"),
                "note": f"gate fila {row} -> idx {'oculto' if imm == 0x1F else imm}",
            })
    return patches


def apply_apps_menu(app, cfg, rows):
    """Aplica los parches dinámicos de apps_menu. Devuelve (cambios, ya_estaban)."""
    patches = apps_menu_patches(app, cfg, rows)
    return apply_feature(app, {"id": "apps_menu", "patches": patches}, True)


def parse_feature_list(text, cfg, flag):
    if not text:
        return []
    ids = [x.strip() for x in text.split(",") if x.strip()]
    if not ids:
        raise ParcheadorError(f"{flag}: no se indicó ninguna feature")
    valid = feature_map(cfg)
    out = []
    for fid in ids:
        if fid not in valid:
            raise ParcheadorError(
                f"feature desconocida '{fid}'. Disponibles: {', '.join(valid.keys())}"
            )
        if fid not in out:
            out.append(fid)
    return out


# ---------------------------------------------------------------------------
# Estructura AOTA
# ---------------------------------------------------------------------------

def validate_aota(blob, label):
    """Valida cabecera y tabla AOTA. Devuelve (header, files, errors)."""
    errors = []
    files = []
    if len(blob) < 0x400:
        return None, files, [f"{label}: imagen demasiado pequeña ({len(blob)} B) para un AOTA"]
    if blob[:4] != AOTA_MAGIC:
        return None, files, [f"{label}: magic inválido {blob[:4]!r} (se esperaba b'AOTA')"]

    stored_hcrc, = struct.unpack_from("<I", blob, 0x04)
    calc_hcrc = zlib.crc32(blob[0x08:0x400]) & 0xFFFFFFFF
    if stored_hcrc != calc_hcrc:
        errors.append(
            f"{label}: CRC de cabecera AOTA no coincide "
            f"(guardado 0x{stored_hcrc:08x}, calculado 0x{calc_hcrc:08x})"
        )

    nfiles, = struct.unpack_from("<I", blob, 0x0C)
    total_size, = struct.unpack_from("<I", blob, 0x14)
    stored_dcrc, = struct.unpack_from("<I", blob, 0x18)
    if total_size != len(blob):
        errors.append(
            f"{label}: tamaño total declarado 0x{total_size:x} != real 0x{len(blob):x}"
        )
    calc_dcrc = zlib.crc32(blob[0x400:]) & 0xFFFFFFFF
    if stored_dcrc != calc_dcrc:
        errors.append(
            f"{label}: CRC de datos AOTA no coincide "
            f"(guardado 0x{stored_dcrc:08x}, calculado 0x{calc_dcrc:08x})"
        )

    if nfiles == 0 or nfiles > 64:
        errors.append(f"{label}: número de ficheros sospechoso: {nfiles}")
        return blob[:0x200], files, errors

    seen_names = set()
    for i in range(nfiles):
        ent = 0x200 + i * 32
        if ent + 32 > 0x400:
            errors.append(f"{label}: tabla de ficheros desborda la cabecera en la entrada {i}")
            break
        raw_name = blob[ent:ent + 16]
        name = raw_name.split(b"\0")[0].decode("utf-8", "replace")
        off, size, _reserved, crc = struct.unpack_from("<IIII", blob, ent + 16)
        if name in seen_names:
            errors.append(f"{label}: nombre de fichero duplicado: {name}")
        seen_names.add(name)
        if off < 0x400 or off + size > len(blob):
            errors.append(
                f"{label}: entrada '{name}' fuera de rango "
                f"(offset 0x{off:x}, tamaño 0x{size:x}, fichero 0x{len(blob):x})"
            )
            continue
        data = blob[off:off + size]
        actual_crc = zlib.crc32(data) & 0xFFFFFFFF
        if actual_crc != crc:
            errors.append(
                f"{label}: CRC32 de '{name}' no coincide "
                f"(tabla 0x{crc:08x}, calculado 0x{actual_crc:08x})"
            )
        files.append((name, data))
    return blob[:0x200], files, errors


def unlzma_strict(data):
    """Descomprime chunks LZMA concatenados y valida cabeceras/longitudes."""
    out = bytearray()
    off = 0
    chunks = 0
    if not data.startswith(b"LZMA"):
        raise ValueError("el fichero no empieza por un chunk 'LZMA'")
    while off < len(data):
        if data[off:off + 4] != b"LZMA":
            raise ValueError(f"se esperaba chunk 'LZMA' en offset 0x{off:x}")
        if off + 16 > len(data):
            raise ValueError(f"cabecera de chunk truncada en offset 0x{off:x}")
        hdr_len, comp_len, raw_len = struct.unpack_from("<III", data, off + 4)
        if hdr_len < 16:
            raise ValueError(f"hdr_len inválido ({hdr_len}) en offset 0x{off:x}")
        end = off + hdr_len + comp_len
        if end > len(data):
            raise ValueError(f"chunk truncado en offset 0x{off:x}")
        try:
            chunk = lzma.decompress(data[off + hdr_len:end])
        except lzma.LZMAError as exc:
            raise ValueError(f"LZMA corrupto en offset 0x{off:x}: {exc}")
        if len(chunk) != raw_len:
            raise ValueError(
                f"chunk en 0x{off:x}: tamaño descomprimido {len(chunk)} != declarado {raw_len}"
            )
        out += chunk
        off = end
        chunks += 1
    if chunks == 0:
        raise ValueError("sin chunks LZMA")
    return bytes(out), chunks


def xml_partitions(xml):
    """Extrae los campos de cada <partition>...</partition> de un ota.xml."""
    parts = []
    for block in re.findall(r"<partition>.*?</partition>", xml, flags=re.S):
        fields = {}
        for tag in ("type", "name", "file_id", "storage_id", "file_name",
                    "file_size", "orig_size", "version", "checksum"):
            m = re.search(rf"<{tag}>([^<]*)</{tag}>", block)
            if m:
                fields[tag] = m.group(1).strip()
        parts.append(fields)
    return parts


def xml_tag(xml, tag):
    m = re.search(rf"<{tag}>([^<]*)</{tag}>", xml)
    return m.group(1).strip() if m else None


def check_version(xml_outer, xml_inner, header, cfg):
    fw = cfg["firmware"]
    exp_name = fw["version_name"]
    exp_board = fw["board_name"]
    commercial = fw["commercial_version"]
    errors = []
    for label, xml in (("AOTA externo", xml_outer), ("AOTA interno", xml_inner)):
        if xml is None:
            continue
        v = xml_tag(xml, "version_name")
        if v is None:
            errors.append(f"{label}: ota.xml sin <version_name>")
        elif v != exp_name:
            errors.append(
                f"{label}: versión no soportada '{v}'. Este parcheador exige "
                f"CMF Watch 3 Pro {commercial} (build {exp_name}, board {exp_board})"
            )
        b = xml_tag(xml, "board_name")
        if b is not None and b != exp_board:
            errors.append(
                f"{label}: board '{b}' no soportada (se requiere '{exp_board}')"
            )
    if header is not None:
        if exp_name.encode() not in header:
            errors.append(
                f"cabecera AOTA externa sin la versión '{exp_name}' "
                f"(se requiere {commercial})"
            )
        if exp_board.encode() not in header:
            errors.append(f"cabecera AOTA externa sin el board '{exp_board}'")
    return errors


def extract_app(blob, cfg, label="imagen"):
    """Desempaqueta hasta app.bin (sin modificarlo). Valida estructura básica."""
    _hdr, files, errs = validate_aota(blob, label)
    if errs:
        raise ParcheadorError("; ".join(errs[:4]))
    F = dict(files)
    for req in ("ota.xml", "TEMP.bin"):
        if req not in F:
            raise ParcheadorError(f"{label}: falta '{req}' en el AOTA externo")
    try:
        temp_raw = unlzma(F["TEMP.bin"])
    except Exception as exc:
        raise ParcheadorError(f"{label}: TEMP.bin no se puede descomprimir: {exc}")
    _ihdr, ifiles, ierrs = validate_aota(temp_raw, "AOTA interno")
    if ierrs:
        raise ParcheadorError("; ".join(ierrs[:4]))
    Fi = dict(ifiles)
    if "app.bin" not in Fi:
        raise ParcheadorError("AOTA interno sin app.bin")
    return F, Fi, _hdr, _ihdr


def classify_feature(app, feat):
    """Devuelve (n_expect, n_new, unknown_list)."""
    n_expect = n_new = 0
    unknown = []
    for p in feat["patches"]:
        off = p["offset"]
        n = len(p["expect"])
        if off < 0 or off + n > len(app):
            unknown.append((p["va"], f"fuera de app.bin (offset 0x{off:x})", None))
            continue
        cur = bytes(app[off:off + n])
        if cur == p["expect"]:
            n_expect += 1
        elif cur == p["new"]:
            n_new += 1
        else:
            unknown.append((p["va"], cur.hex(), p))
    return n_expect, n_new, unknown


def apply_feature(app, feat, disable):
    """Aplica (disable=True) o revierte (disable=False) una feature.

    Devuelve (n_cambios, n_ya_estaban). Lanza ParcheadorError si algún sitio
    no contiene ni los bytes originales ni los parcheados esperados.
    """
    writes = []
    already = 0
    problems = []
    for p in feat["patches"]:
        off = p["offset"]
        n = len(p["expect"])
        if off < 0 or off + n > len(app):
            problems.append(f"VA 0x{p['va']:08x}: fuera de app.bin (offset 0x{off:x})")
            continue
        cur = bytes(app[off:off + n])
        target = p["new"] if disable else p["expect"]
        source = p["expect"] if disable else p["new"]
        if cur == target:
            already += 1
        elif cur == source:
            writes.append((off, target))
        else:
            problems.append(
                f"VA 0x{p['va']:08x}: bytes actuales {cur.hex()}, se esperaba "
                f"{source.hex()} (o ya parcheado {target.hex()})"
            )
    if problems:
        raise ParcheadorError(
            f"feature '{feat['id']}': los bytes esperados no coinciden:\n  - "
            + "\n  - ".join(problems)
            + "\nLa imagen no corresponde a la versión esperada o ya fue modificada de otra forma."
        )
    for off, data in writes:
        app[off:off + len(data)] = data
    return len(writes), already


def update_acth_checksums(app):
    """Recalcula los checksums ACTH de app.bin (algoritmo SDK: 0xffffffff - sum32)."""
    if len(app) < 0x40 or app[:4] != ACTH_MAGIC:
        raise ParcheadorError(f"app.bin sin magic ACTH (encontrado {bytes(app[:4])!r})")
    img_size, = struct.unpack_from("<I", app, 0x18)
    hdr_size, = struct.unpack_from("<H", app, 0x24)
    if hdr_size < 0x40 or hdr_size > 0x4000 or img_size == 0 or hdr_size + img_size > len(app):
        raise ParcheadorError(
            f"app.bin: cabecera ACTH inconsistente (hdr_size=0x{hdr_size:x}, "
            f"img_size=0x{img_size:x}, len=0x{len(app):x})"
        )
    body = bytes(app[hdr_size:hdr_size + img_size])
    img_ck = (0xFFFFFFFF - u32le(body)) & 0xFFFFFFFF
    struct.pack_into("<I", app, 0x1C, img_ck)
    hdr_zero = bytearray(app[:hdr_size])
    hdr_zero[0x20:0x24] = b"\0\0\0\0"
    hdr_ck = (0xFFFFFFFF - u32le(bytes(hdr_zero))) & 0xFFFFFFFF
    struct.pack_into("<I", app, 0x20, hdr_ck)
    return img_ck, hdr_ck


def rebuild_image(blob, cfg, app_bytes):
    """Reconstruye el AOTA completo a partir de app.bin modificado."""
    hdr_o, files_o = parse_aota(blob)
    F = dict(files_o)
    temp_raw = unlzma(F["TEMP.bin"])
    hdr_i, files_i = parse_aota(temp_raw)
    Fi = dict(files_i)

    crc_app = zlib.crc32(app_bytes) & 0xFFFFFFFF
    xml_i = Fi["ota.xml"].decode()
    if "<name>fw0_sys</name>" not in xml_i:
        raise ParcheadorError("ota.xml interno sin partición fw0_sys")
    xml_i2 = set_xml_partition(xml_i, "fw0_sys", checksum="0x%08x" % crc_app)
    if ("<checksum>0x%08x</checksum>" % crc_app) not in xml_i2:
        raise ParcheadorError("no se pudo actualizar el checksum de fw0_sys en ota.xml interno")
    files_i2 = [
        (n, app_bytes if n == "app.bin" else xml_i2.encode() if n == "ota.xml" else b)
        for n, b in files_i
    ]
    new_temp_raw = build_aota(hdr_i, files_i2)
    if len(new_temp_raw) != len(temp_raw):
        raise ParcheadorError(
            f"el tamaño del AOTA interno cambió ({len(temp_raw)} -> {len(new_temp_raw)}); "
            "no se puede reempacar con el mismo layout"
        )
    lz_temp = lzma_chunks(new_temp_raw)
    crc_lz = zlib.crc32(lz_temp) & 0xFFFFFFFF
    xml_o = F["ota.xml"].decode()
    if "<name>fw0_temp</name>" not in xml_o:
        raise ParcheadorError("ota.xml externo sin partición fw0_temp")
    xml_o2 = set_xml_partition(
        xml_o,
        "fw0_temp",
        file_size=hex(len(lz_temp)),
        orig_size=hex(len(lz_temp)),
        checksum="0x%08x" % crc_lz,
    )
    files_o2 = [
        (n, lz_temp if n == "TEMP.bin" else xml_o2.encode() if n == "ota.xml" else b)
        for n, b in files_o
    ]
    img = build_aota(hdr_o, files_o2)
    return img, {
        "crc_app": crc_app,
        "crc_lz": crc_lz,
        "inner_size": len(new_temp_raw),
        "temp_size": len(lz_temp),
    }


# ---------------------------------------------------------------------------
# Verificación
# ---------------------------------------------------------------------------

def verify_blob(blob, cfg):
    """Verifica estructura/CRC de la imagen. Devuelve dict con errors/warnings/lines."""
    errors = []
    warnings = []
    lines = []

    hdr_o, files_o, errs = validate_aota(blob, "AOTA externo")
    errors += errs
    if not files_o:
        return {"errors": errors, "warnings": warnings, "lines": lines}

    F = dict(files_o)
    xml_o = None
    if "ota.xml" not in F:
        errors.append("AOTA externo sin ota.xml")
    else:
        try:
            xml_o = F["ota.xml"].decode("utf-8")
        except UnicodeDecodeError:
            errors.append("ota.xml externo no es UTF-8 válido")
        else:
            parts = xml_partitions(xml_o)
            n_decl = xml_tag(xml_o, "partitionsNum")
            if n_decl is not None and int(n_decl) != len(parts):
                errors.append(
                    f"ota.xml externo: <partitionsNum>={n_decl} != {len(parts)} particiones"
                )
            for p in parts:
                fn = p.get("file_name")
                if not fn:
                    continue
                if fn not in F:
                    errors.append(f"ota.xml externo declara '{fn}' pero falta en el AOTA")
                    continue
                data = F[fn]
                if p.get("file_size") is not None:
                    try:
                        declared = int(p["file_size"], 0)
                    except ValueError:
                        declared = None
                    if declared is not None and declared != len(data):
                        errors.append(
                            f"ota.xml externo: file_size de {fn} 0x{declared:x} != 0x{len(data):x}"
                        )
                if p.get("name") == "fw0_temp" and p.get("checksum") is not None:
                    want = "0x%08x" % (zlib.crc32(data) & 0xFFFFFFFF)
                    if p["checksum"].lower() != want:
                        errors.append(
                            f"ota.xml externo: checksum de fw0_temp {p['checksum']} != {want}"
                        )
                if p.get("name") == "fw0_temp" and p.get("orig_size") is not None:
                    if p["orig_size"].lower() != hex(len(data)):
                        errors.append(
                            f"ota.xml externo: orig_size de fw0_temp {p['orig_size']} "
                            f"!= {hex(len(data))}"
                        )

    xml_i = None
    app = None
    if "TEMP.bin" not in F:
        errors.append("AOTA externo sin TEMP.bin")
    else:
        temp = F["TEMP.bin"]
        try:
            temp_raw, nchunks = unlzma_strict(temp)
            lines.append(
                f"TEMP.bin: {len(temp)} B, {nchunks} chunks LZMA, "
                f"{len(temp_raw)} B descomprimidos"
            )
        except ValueError as exc:
            errors.append(f"TEMP.bin corrupto: {exc}")
            temp_raw = None
        if temp_raw is not None:
            hdr_i, files_i, ierrs = validate_aota(temp_raw, "AOTA interno")
            errors += ierrs
            Fi = dict(files_i)
            if "ota.xml" not in Fi or "app.bin" not in Fi:
                errors.append("AOTA interno: faltan ota.xml y/o app.bin")
            else:
                try:
                    xml_i = Fi["ota.xml"].decode("utf-8")
                except UnicodeDecodeError:
                    errors.append("ota.xml interno no es UTF-8 válido")
                app = Fi["app.bin"]
                lines.append(f"AOTA interno: {len(temp_raw)} B, ficheros: "
                             + ", ".join(n for n, _ in files_i))
                if xml_i is not None:
                    parts_i = xml_partitions(xml_i)
                    n_decl_i = xml_tag(xml_i, "partitionsNum")
                    if n_decl_i is not None and int(n_decl_i) != len(parts_i):
                        errors.append(
                            f"ota.xml interno: <partitionsNum>={n_decl_i} != {len(parts_i)}"
                        )
                    crc_app = zlib.crc32(app) & 0xFFFFFFFF
                    for p in parts_i:
                        fn = p.get("file_name")
                        if not fn:
                            continue
                        if fn not in Fi:
                            errors.append(f"ota.xml interno declara '{fn}' pero falta")
                            continue
                        data = Fi[fn]
                        if p.get("file_size") is not None:
                            try:
                                if int(p["file_size"], 0) != len(data):
                                    errors.append(
                                        f"ota.xml interno: file_size de {fn} "
                                        f"{p['file_size']} != {hex(len(data))}"
                                    )
                            except ValueError:
                                pass
                        if p.get("name") == "fw0_sys":
                            want = "0x%08x" % crc_app
                            if p.get("checksum", "").lower() != want:
                                errors.append(
                                    f"ota.xml interno: checksum de fw0_sys "
                                    f"{p.get('checksum')} != {want} (crc32 de app.bin)"
                                )
                            if p.get("orig_size") is not None:
                                try:
                                    if int(p["orig_size"], 0) != len(app):
                                        errors.append(
                                            f"ota.xml interno: orig_size de fw0_sys "
                                            f"{p['orig_size']} != {hex(len(app))}"
                                        )
                                except ValueError:
                                    pass
                    lines.append(f"ota.xml interno: checksum fw0_sys = 0x{crc_app:08x} "
                                 "(crc32 de app.bin)")

    errors += check_version(xml_o, xml_i, hdr_o, cfg)

    if app is not None:
        if app[:4] != ACTH_MAGIC:
            errors.append(f"app.bin sin magic ACTH (encontrado {bytes(app[:4])!r})")
        else:
            try:
                img_size, = struct.unpack_from("<I", app, 0x18)
                hdr_size, = struct.unpack_from("<H", app, 0x24)
                if hdr_size + img_size > len(app) or hdr_size < 0x40:
                    raise ValueError("tamaños fuera de rango")
                body = app[hdr_size:hdr_size + img_size]
                calc_img = (0xFFFFFFFF - u32le(body)) & 0xFFFFFFFF
                hdr_zero = bytearray(app[:hdr_size])
                hdr_zero[0x20:0x24] = b"\0\0\0\0"
                calc_hdr = (0xFFFFFFFF - u32le(bytes(hdr_zero))) & 0xFFFFFFFF
                stored_img, = struct.unpack_from("<I", app, 0x1C)
                stored_hdr, = struct.unpack_from("<I", app, 0x20)
                if stored_img != calc_img:
                    errors.append(
                        f"app.bin: checksum ACTH de imagen 0x{stored_img:08x} "
                        f"!= 0x{calc_img:08x}"
                    )
                if stored_hdr != calc_hdr:
                    errors.append(
                        f"app.bin: checksum ACTH de cabecera 0x{stored_hdr:08x} "
                        f"!= 0x{calc_hdr:08x}"
                    )
                lines.append(
                    f"app.bin: {len(app)} B, checksums ACTH img=0x{stored_img:08x} "
                    f"hdr=0x{stored_hdr:08x}"
                )
            except (struct.error, ValueError) as exc:
                errors.append(f"app.bin: cabecera ACTH inválida ({exc})")

        for feat in cfg["features"]:
            n_exp, n_new, unknown = classify_feature(app, feat)
            total = len(feat["patches"])
            if n_new == total:
                state = "desactivada"
            elif n_exp == total:
                state = "activa"
            elif n_new == 0 and n_exp == 0:
                state = "desconocida"
            else:
                state = "mixta"
                warnings.append(
                    f"feature '{feat['id']}' en estado mixto "
                    f"({n_new} parcheados / {n_exp} originales / {len(unknown)} desconocidos)"
                )
            if unknown and state in ("desconocida",):
                warnings.append(
                    f"feature '{feat['id']}': {len(unknown)} sitio(s) con bytes no reconocidos"
                )
            lines.append(f"feature {feat['id']}: {state} "
                         f"({n_new}/{total} parches aplicados, {n_exp} originales)")
            for va, got, _p in unknown[:5]:
                warnings.append(
                    f"feature '{feat['id']}' VA 0x{va:08x}: bytes inesperados ({got})"
                )

    return {"errors": errors, "warnings": warnings, "lines": lines}


# ---------------------------------------------------------------------------
# Comandos
# ---------------------------------------------------------------------------

def resolve_out_path(image_path, out_arg):
    out = Path(out_arg)
    try:
        if out.exists() and out.resolve() == Path(image_path).resolve():
            raise ParcheadorError("--out no puede ser el mismo fichero que --image")
    except OSError:
        pass
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def write_atomic(path, data):
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def cmd_list(args):
    cfg = load_config(args.features)
    fw = cfg["firmware"]
    app = None
    if args.image:
        blob = Path(args.image).read_bytes()
        _F, Fi, _h, _ih = extract_app(blob, cfg, Path(args.image).name)
        app = Fi["app.bin"]

    rows = []
    for feat in cfg["features"]:
        total = len(feat["patches"])
        if app is not None:
            n_exp, n_new, unknown = classify_feature(app, feat)
            if n_new == total:
                estado = f"desactivada ({n_new}/{total})"
            elif n_exp == total:
                estado = f"activa ({n_exp}/{total} originales)"
            elif n_new == 0 and n_exp == 0:
                estado = "desconocida (bytes no coinciden)"
            else:
                estado = f"mixta ({n_new} parcheados, {n_exp} originales, {len(unknown)} desconocidos)"
        else:
            estado = f"por defecto activa; desactivable con --disable {feat['id']}"
        rows.append(
            {
                "id": feat["id"],
                "title": feat["title"],
                "description": feat.get("description", ""),
                "sites": len(feat["patches"]),
                "vas": [f"0x{p['va']:08x}" for p in feat["patches"]],
                "state": estado,
            }
        )
    if args.json:
        print(json.dumps(
            {"firmware": {k: fw[k] for k in ("commercial_version", "version_name",
                                             "board_name", "base_va")},
             "features": rows},
            ensure_ascii=False, indent=2))
        return 0
    print(f"Parcheador CMF Watch 3 Pro — firmware {fw['commercial_version']} "
          f"(build {fw['version_name']}, board {fw['board_name']})")
    print(f"Definiciones: {Path(args.features) if args.features else DEFAULT_FEATURES}")
    if args.image:
        print(f"Imagen inspeccionada: {args.image}")
    for row in rows:
        print(f"{row['id']}: {row['title']}")
        if row["description"]:
            print(f"    {row['description']}")
        print(f"    Sitios ({row['sites']}): {', '.join(row['vas'])}")
        print(f"    Estado: {row['state']}")
    return 0


def cmd_build(args):
    cfg = load_config(args.features)
    disable = parse_feature_list(args.disable, cfg, "--disable")
    enable = parse_feature_list(args.enable, cfg, "--enable")
    if not disable and not enable:
        raise ParcheadorError("indica al menos una feature con --disable o --enable")
    both = set(disable) & set(enable)
    if both:
        raise ParcheadorError(
            "no se puede pedir a la vez --disable y --enable para: " + ", ".join(sorted(both))
        )

    check_feature_conflicts(cfg, disable)

    img_path = Path(args.image)
    if not img_path.is_file():
        raise ParcheadorError(f"no existe la imagen de entrada: {img_path}")
    blob = img_path.read_bytes()
    out_path = resolve_out_path(img_path, args.out)

    F, Fi, hdr_o, _hdr_i = extract_app(blob, cfg, img_path.name)
    xml_o = F["ota.xml"].decode("utf-8")
    xml_i_orig = Fi["ota.xml"].decode("utf-8")
    errs = check_version(xml_o, xml_i_orig, hdr_o, cfg)
    if errs:
        raise ParcheadorError("\n".join(errs))
    print(f"Imagen de entrada: {img_path} ({len(blob)} B)")
    print(f"Firmware verificado: {cfg['firmware']['commercial_version']} "
          f"(build {cfg['firmware']['version_name']}, board {cfg['firmware']['board_name']})")

    app = bytearray(Fi["app.bin"])
    fmap = feature_map(cfg)
    total_changes = 0
    grupo_apps = [fid for fid in disable if (fmap.get(fid) or {}).get("group") == "apps_menu"]
    for fid in disable:
        if fid in grupo_apps:
            continue
        changed, already = apply_feature(app, fmap[fid], disable=True)
        total_changes += changed
        print(f"{fid}: desactivar -> {changed} sitio(s) parcheados, "
              f"{already} ya estaban parcheados")
    if grupo_apps:
        rows = [int(fmap[fid]["row"]) for fid in grupo_apps]
        changed, already = apply_apps_menu(app, cfg, rows)
        total_changes += changed
        print(f"apps_menu: {len(rows)} app(s) ocultas ({', '.join(grupo_apps)}) -> "
              f"{changed} sitio(s) parcheados, {already} ya estaban")
    for fid in enable:
        changed, already = apply_feature(app, fmap[fid], disable=False)
        total_changes += changed
        print(f"{fid}: habilitar -> {changed} sitio(s) restaurados, "
              f"{already} ya estaban originales")

    if total_changes == 0:
        print("Sin cambios: la salida será idéntica a la entrada.")
        result = blob
        write_atomic(out_path, result)
    else:
        img_ck, hdr_ck = update_acth_checksums(app)
        app_bytes = bytes(app)
        print(f"ACTH app.bin: img checksum 0x{img_ck:08x}, hdr checksum 0x{hdr_ck:08x}")
        result, meta = rebuild_image(blob, cfg, app_bytes)
        print(f"AOTA interno reconstruido: {meta['inner_size']} B (tamaño conservado)")
        print(f"TEMP.bin recomprimido: {meta['temp_size']} B, crc32 0x{meta['crc_lz']:08x}")
        # Validación interna antes de escribir
        check = verify_blob(result, cfg)
        if check["errors"]:
            raise ParcheadorError(
                "la imagen generada no pasa la verificación interna:\n  - "
                + "\n  - ".join(check["errors"])
            )
        write_atomic(out_path, result)

    sha = hashlib.sha256(result).hexdigest()
    print(f"Escrito: {out_path} ({len(result)} B)")
    print(f"SHA-256: {sha}")
    return 0


def cmd_verify(args):
    cfg = load_config(args.features)
    img_path = Path(args.image)
    if not img_path.is_file():
        raise ParcheadorError(f"no existe la imagen: {img_path}")
    blob = img_path.read_bytes()
    res = verify_blob(blob, cfg)
    if args.json:
        print(json.dumps(
            {
                "ok": not res["errors"],
                "image": str(img_path),
                "sha256": hashlib.sha256(blob).hexdigest(),
                "errors": res["errors"],
                "warnings": res["warnings"],
                "lines": res["lines"],
            },
            ensure_ascii=False, indent=2))
    else:
        print(f"Verificando: {img_path} ({len(blob)} B)")
        for line in res["lines"]:
            print(f"  {line}")
        for w in res["warnings"]:
            print(f"ADVERTENCIA: {w}")
        for e in res["errors"]:
            print(f"ERROR: {e}", file=sys.stderr)
        if res["errors"]:
            print(f"Resultado: FALLO ({len(res['errors'])} error(es))", file=sys.stderr)
        else:
            print(f"Resultado: OK — SHA-256 {hashlib.sha256(blob).hexdigest()}")
    return 0 if not res["errors"] else 1


def build_parser():
    p = argparse.ArgumentParser(
        prog="parcheador.py",
        description="Parcheador declarativo de firmware para CMF Watch 3 Pro 1.0.1.77",
    )
    sub = p.add_subparsers(dest="command", required=True)

    lp = sub.add_parser("list", help="lista features disponibles y su estado")
    lp.add_argument("--image", help="imagen AOTA para inspeccionar el estado actual")
    lp.add_argument("--features", help="ruta alternativa a features.json")
    lp.add_argument("--json", action="store_true", help="salida en JSON")
    lp.set_defaults(func=cmd_list)

    bp = sub.add_parser("build", help="construye una imagen parcheada")
    bp.add_argument("--image", required=True, help="imagen AOTA oficial de entrada")
    bp.add_argument("--disable", help="feature(s) a desactivar, separadas por comas")
    bp.add_argument("--enable", help="feature(s) a restaurar, separadas por comas")
    bp.add_argument("--out", required=True, help="imagen AOTA de salida")
    bp.add_argument("--features", help="ruta alternativa a features.json")
    bp.set_defaults(func=cmd_build)

    vp = sub.add_parser("verify", help="verifica CRC/estructura de una imagen AOTA")
    vp.add_argument("image", help="imagen AOTA a verificar")
    vp.add_argument("--features", help="ruta alternativa a features.json")
    vp.add_argument("--json", action="store_true", help="salida en JSON")
    vp.set_defaults(func=cmd_verify)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ParcheadorError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
