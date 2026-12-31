"""Local Windows preview. Open the note editor only once its own server is listening."""

import argparse
import asyncio
import sys
import webbrowser

import httpx
import uvicorn

URL = "http://127.0.0.1:8019"


async def preview(check):
    server = uvicorn.Server(
        uvicorn.Config(
            "trueintent.api:app", host="127.0.0.1", port=8019, access_log=False
        )
    )
    task = asyncio.create_task(server.serve())
    try:
        while not server.started:
            if task.done():
                await task
                raise RuntimeError("工作台启动失败，请核对终端中的错误信息。")
            await asyncio.sleep(0.1)
        async with httpx.AsyncClient(base_url=URL, trust_env=False) as client:
            status = (
                (await client.get("/api/materials/ocr-local/status"))
                .raise_for_status()
                .json()
            )
            print(
                "封面文字识别",
                "可用" if status["available"] else "不可用，请手动填写封面文字",
                flush=True,
            )
            if check:
                page = (await client.get("/")).raise_for_status()
                reply = (
                    (
                        await client.post(
                            "/api/review/creator/xhs",
                            json={
                                "title": "双人共168元",
                                "body": "每人168元，双人336元。",
                            },
                        )
                    )
                    .raise_for_status()
                    .json()
                )
                if 'id="root"' not in page.text or not any(
                    f["category"] == "condition" for f in reply["findings"]
                ):
                    raise RuntimeError("前端或计价检查失败。")
                print(sys.version.split()[0], "首页与计价检查通过", flush=True)
                return
        editor = URL + "/#creator/xhs"
        print("小红书笔记试用工作台", editor, "关闭请按 Ctrl+C", flush=True)
        webbrowser.open(editor)
        await task
    finally:
        server.should_exit = True
        await task


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    asyncio.run(preview(parser.parse_args().check))
