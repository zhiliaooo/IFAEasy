# -*- coding: utf-8 -*-
"""Parse native METHOD ST text into UpdateSTMethod request fields."""
import re

HEADER_RE = re.compile(r"^METHOD\s+(?:(PUBLIC|PRIVATE|PROTECTED|INTERNAL)\s+)?([A-Za-z_]\w*)(?:\s*:\s*(.+?))?\s*$")
VAR_RE = re.compile(r"^([A-Za-z_]\w*)\s*:\s*(.+?)\s*;\s*$")
ATTR_RE = re.compile(r"\{attribute\s+'([^']+)'(?:\s*:=\s*'([^']*)')?\s*\}")
GROUP_MAP = {
    "VAR_INPUT": "inputVars",
    "VAR_OUTPUT": "outputVars",
    "VAR_IN_OUT": "inOutVars",
    "VAR": "localVars",
    "VAR_TEMP": "tempVars",
}
ACCESS_MAP = {
    "PUBLIC": "mPublic",
    "PRIVATE": "mPrivate",
    "PROTECTED": "mProtected",
    "INTERNAL": "mInternal",
}
NON_ST_LANGUAGES = {"sT", "ST", "st", "default01", "1", 1}


def _norm(text):
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def _strip_block_comments(text):
    return re.sub(r"\(\*.*?\*\)", "", text, flags=re.S)


def _split_inline_comment(line):
    in_str = None
    i = 0
    while i < len(line) - 1:
        c = line[i]
        if in_str:
            if c == in_str:
                in_str = None
        elif c in ("'", '"'):
            in_str = c
        elif c == "/" and line[i + 1] == "/":
            return line[:i], line[i + 2:]
        i += 1
    return line, ""


def is_st_language(lang):
    return lang in NON_ST_LANGUAGES or str(lang).upper() == "ST"


def parse_method_text(decl_text, body_text):
    decl = _strip_block_comments(_norm(decl_text))
    body = _norm(body_text)
    lines = decl.split("\n")
    header_idx = None
    header_line = ""
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("//") or s.startswith("{"):
            continue
        header_idx = i
        code, _inline = _split_inline_comment(raw)
        header_line = code.strip()
        break
    if header_idx is None:
        raise ValueError("METHOD header not found")
    m = HEADER_RE.match(header_line)
    if not m:
        raise ValueError("unrecognized METHOD header: %r" % lines[header_idx])
    access_word, name, return_type = m.group(1), m.group(2), m.group(3)
    if access_word is None and name in ACCESS_MAP:
        raise ValueError("unrecognized METHOD header: %r" % lines[header_idx])
    parsed = {
        "name": name,
        "language": "sT",
        "access": ACCESS_MAP.get(access_word, "mNone") if access_word else "mNone",
        "variablesGroups": [],
        "varsGroupCount": 0,
        "body": body,
    }
    if return_type:
        parsed["ReturnChoiceType"] = return_type.strip()

    groups = []
    i = header_idx + 1
    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        i += 1
        if not s or s.startswith("//") or s.startswith("{"):
            continue
        tokens = s.split()
        head = tokens[0]
        if head not in GROUP_MAP:
            raise ValueError("unexpected line in METHOD declaration: %r" % s)
        gtype = GROUP_MAP[head]
        mods = set(tokens[1:])
        variables = []
        pending_docs = []
        pending_attrs = []
        closed = False
        while i < len(lines):
            line = lines[i]
            i += 1
            ls = line.strip()
            if ls == "END_VAR":
                closed = True
                break
            if not ls:
                continue
            if ls.startswith("//"):
                pending_docs.append(ls[3:] if ls.startswith("///") else ls[2:])
                continue
            if ls.startswith("{"):
                for am in ATTR_RE.finditer(ls):
                    pending_attrs.append({"name": am.group(1), "value": am.group(2) or ""})
                continue
            code, inline = _split_inline_comment(line)
            code = code.strip()
            inline_doc = inline[1:] if inline.startswith("/") else inline
            if not code:
                if inline_doc.strip():
                    pending_docs.append(" " + inline_doc.strip())
                continue
            vm = VAR_RE.match(code)
            if not vm:
                raise ValueError("unrecognized variable declaration: %r" % ls)
            vname, rest = vm.group(1), vm.group(2)
            init = None
            if ":=" in rest:
                type_part, init_part = rest.split(":=", 1)
                vtype = type_part.strip()
                init = init_part.strip()
            else:
                vtype = rest.strip()
            if not vtype or (init is not None and not init):
                raise ValueError("invalid variable declaration: %r" % ls)
            var = {"name": vname, "type": vtype}
            if init is not None:
                var["initialvalue"] = {"simpleValue": {"value": init}}
            docs = list(pending_docs)
            if inline_doc.strip():
                docs.append(" " + inline_doc.strip())
            if docs:
                var["documentation"] = "\n".join(docs)
            if pending_attrs:
                var["attributes"] = list(pending_attrs)
            pending_docs = []
            pending_attrs = []
            variables.append(var)
        if not closed:
            raise ValueError("missing END_VAR for %s" % head)
        groups.append({"type": gtype, "isRetain": "RETAIN" in mods, "isConstant": "CONSTANT" in mods,
                       "variables": variables, "variablesCount": len(variables)})
    parsed["variablesGroups"] = groups
    parsed["varsGroupCount"] = len(groups)
    return parsed


def _merge_variable(parsed_var, current_var):
    merged = dict(current_var or {})
    merged["name"] = parsed_var["name"]
    merged["type"] = parsed_var["type"]
    if "initialvalue" in parsed_var:
        merged["initialvalue"] = parsed_var["initialvalue"]
    else:
        merged.pop("initialvalue", None)
    if "documentation" in parsed_var:
        merged["documentation"] = parsed_var["documentation"]
    else:
        merged.pop("documentation", None)
    if "attributes" in parsed_var:
        merged["attributes"] = parsed_var["attributes"]
    return merged


def build_method_update_request(device_id, node_id, current_method, parsed):
    current = current_method or {}
    method = dict(current)
    if not parsed.get("ReturnChoiceType"):
        method.pop("ReturnChoiceType", None)
        method.pop("returnType", None)
    else:
        method["ReturnChoiceType"] = parsed["ReturnChoiceType"]
        method["returnType"] = parsed["ReturnChoiceType"]
    method["name"] = parsed["name"]
    method["access"] = parsed["access"]
    if current.get("language"):
        method["language"] = current["language"]
    else:
        method["language"] = parsed.get("language", "sT")
    method["body"] = parsed["body"]
    cur_groups = {}
    for g in current.get("variablesGroups") or []:
        if isinstance(g, dict) and g.get("type"):
            cur_groups[g.get("type")] = g
    merged_groups = []
    for pg in parsed.get("variablesGroups") or []:
        cg = cur_groups.get(pg.get("type"), {}) or {}
        mg = {k: v for k, v in cg.items()
              if k not in ("variables", "variablesCount", "isRetain", "isConstant")}
        mg["type"] = pg["type"]
        mg["isRetain"] = pg.get("isRetain", cg.get("isRetain", False))
        mg["isConstant"] = pg.get("isConstant", cg.get("isConstant", False))
        cur_vars = {v.get("name"): v for v in (cg.get("variables") or []) if isinstance(v, dict)}
        mvars = [_merge_variable(pv, cur_vars.get(pv["name"], {})) for pv in pg.get("variables") or []]
        mg["variables"] = mvars
        mg["variablesCount"] = len(mvars)
        merged_groups.append(mg)
    method["variablesGroups"] = merged_groups
    method["varsGroupCount"] = len(merged_groups)
    return {"deviceId": device_id, "nodeId": node_id, "method": method}
