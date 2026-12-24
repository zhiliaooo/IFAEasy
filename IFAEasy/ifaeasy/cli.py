# -*- coding: utf-8 -*-
"""Internal CLI entry for debugging and integration tests (same core as MCP tools)."""
import argparse
import json
import sys

from ifaeasy import grpc_client, tools_st


def build_parser():
    p = argparse.ArgumentParser(prog="python -m ifaeasy.cli", description="IFAEasy internal CLI")
    sub = p.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("export", help="export PLC ST tree")
    exp.add_argument("--plc", default="", help="PLC device name")
    exp.add_argument("--out", default="ifa-st-out", help="output directory")
    app = sub.add_parser("apply", help="apply local ST changes and compile-check")
    app.add_argument("--out", default="ifa-st-out", help="export directory")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "export":
        client = grpc_client.get_client()
        res = tools_st.export_st(client, args.plc, args.out)
    elif args.command == "apply":
        client = grpc_client.get_client()
        res = tools_st.apply_st(client, args.out)
    else:
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
