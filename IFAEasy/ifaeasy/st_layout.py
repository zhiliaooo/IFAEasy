# -*- coding: utf-8 -*-
"""Native ST text splitting/assembly, v2-like path planning, and manifest helpers."""
import hashlib
import json
import os

MANIFEST_DIR = ".ifa-st"
BASELINE_SUBDIR = ".ifa-st/baseline"

CODE_TYPES = {"Logic_PRG", "Logic_FB", "Logic_FUN"}
DECL_ONLY_TYPES = {"Logic_GV", "Logic_Enum", "Logic_Struct", "Logic_Union", "Logic_Alias"}
MEMBER_TYPES = {"Logic_POU_Method", "Logic_POU_Action"}


def _norm_newlines(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def split_native_st(native_text):
    text = _norm_newlines(native_text)
    idx = text.find("(*{")
    if idx < 0:
        raise ValueError("metadata line not found")
    before = text[:idx]
    meta_tail = text[idx:]

    lines = before.split("\n")
    body_idx = None
    for i, line in enumerate(lines):
        if line == "Body":
            body_idx = i
            break
    if body_idx is not None:
        end_idx = None
        for j in range(body_idx + 1, len(lines)):
            if lines[j] == "EndBody":
                end_idx = j
                break
        if end_idx is not None:
            decl_lines = lines[:body_idx]
            while decl_lines and decl_lines[-1].strip() == "":
                decl_lines.pop()
            decl = ("\n".join(decl_lines) + "\n") if decl_lines else None
            body = "\n".join(lines[body_idx + 1:end_idx])
            return {"decl": decl, "body": body, "meta_tail": meta_tail}

    decl = before if before.endswith("\n") else before + "\n"
    return {"decl": decl, "body": None, "meta_tail": meta_tail}


def assemble_native(decl, body, meta_tail, *, is_action=False, action_header=None):
    if not meta_tail or "(*{" not in meta_tail:
        raise ValueError("meta_tail is required")
    if is_action:
        if body is None or not action_header:
            raise ValueError("action needs body and action_header")
        return action_header + "\nBody\n" + body + "\nEndBody\n" + meta_tail
    if body is None:
        if decl is None:
            raise ValueError("decl is required")
        return decl + meta_tail
    if decl is None:
        raise ValueError("decl is required for code object")
    return decl + "\nBody\n" + body + "\nEndBody\n" + meta_tail


def object_file_paths(parent_parts, name, node_type, parent_name=None):
    parent = list(parent_parts)
    if node_type in CODE_TYPES:
        dir_parts = parent + [name]
        prefix = "/".join(dir_parts)
        return {"dir_parts": dir_parts,
                "files": {"decl": prefix + "/" + name + ".decl.st",
                          "impl": prefix + "/" + name + ".st"}}
    if node_type == "Logic_POU_Method":
        if not parent_name:
            raise ValueError("parent_name required for method")
        prefix = "/".join(parent)
        stem = parent_name + "." + name
        return {"dir_parts": parent,
                "files": {"decl": prefix + "/" + stem + ".decl.st",
                          "impl": prefix + "/" + stem + ".st"}}
    if node_type == "Logic_POU_Action":
        if not parent_name:
            raise ValueError("parent_name required for action")
        prefix = "/".join(parent)
        return {"dir_parts": parent,
                "files": {"decl": None, "impl": prefix + "/" + parent_name + "." + name + ".st"}}
    if node_type in DECL_ONLY_TYPES:
        prefix = "/".join(parent)
        return {"dir_parts": parent,
                "files": {"decl": prefix + "/" + name + ".decl.st", "impl": None}}
    raise ValueError("unsupported node type: %s" % node_type)


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_text(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return _norm_newlines(f.read())


def write_text(path, text):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(_norm_newlines(text))


def manifest_path(out_dir):
    return os.path.join(out_dir, MANIFEST_DIR, "manifest.json")


def load_manifest(out_dir):
    p = manifest_path(out_dir)
    if not os.path.isfile(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save_manifest(out_dir, manifest):
    p = manifest_path(out_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
