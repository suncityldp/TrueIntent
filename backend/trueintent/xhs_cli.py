"""Run one Skill JSON request without a connected MCP client."""

import asyncio
import json
import sys
from pathlib import Path

from .review_tools import call


def main():
    try:
        name = sys.argv[1]
        raw = sys.stdin.buffer.read() if name == "-" else Path(name).read_bytes()
        args = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(args, dict) or args.get("platform") != "xiaohongshu":
            raise ValueError('图文输入须指定 platform="xiaohongshu"')
        result = asyncio.run(call("trueintent_creator_preflight", args))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise SystemExit("无法读取请求，请检查文件与 UTF-8 JSON 格式。") from None
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
