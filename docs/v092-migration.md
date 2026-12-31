# 安装、升级与恢复

## 本机启动

从仓库根目录准备 Python 3.12、Node 20.19.5。Windows 例子将工作文件放在项目所在盘。请给正式业务数据、试用和回归分配不同目录。前端 npm ci 会重建本目录的 node_modules。

```powershell
py -3.12 -m venv .tmp/v092
$python = (Resolve-Path .tmp/v092/Scripts/python.exe).Path
$env:PYTHONPATH = (Resolve-Path backend).Path
$env:PYTHONUTF8 = '1'
$env:TRUEINTENT_DB = Join-Path $PWD '.tmp/trial-092/workbench.sqlite3'
& $python -m pip install -c backend/constraints-v092.txt -r backend/requirements.txt
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
& $python -m uvicorn trueintent.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

打开 [本机工作台](http://127.0.0.1:8000)。基础安装支持手动框和文本。Linux 使用 python3.12 -m venv 与相应 bin/python，环境变量同名。容器通过 docker compose up --build 启动，绑定 127.0.0.1。现有服务运行时不要重复使用其端口和目录。TRUEINTENT_LOOPBACK_CONTAINER 仅用于由主机回环端口隔离的容器，不能与 LAN 或公网端口映射同时使用。侧栏从浏览器扩展页加载 extensions/chrome-sidebar，更新后重新加载扩展，先导出历史草稿。本版没有增加全站读取权限。

## OCR 与离线准备

服务进程安装 [RapidOCR ONNX Runtime 1.4.4](https://pypi.org/project/rapidocr-onnxruntime/1.4.4/) 及 ONNX Runtime 1.23.2。RapidOCR 发行包采用 Apache-2.0，内含 [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) 中文 PP-OCRv4 检测、识别和移动方向分类的 ONNX 权重，沿用上游模型和依赖的许可与署名。ONNX Runtime 采用 MIT。项目自身许可证不变。二进制和权重不入库。首次准备可在同平台、同 Python 版本的联网机器上进行。

```powershell
& $python -m pip download --only-binary=:all: -c backend/constraints-v092.txt -r backend/requirements.txt -r backend/requirements-ocr.txt -d .tmp/wheels
& $python -m pip install --no-index --find-links .tmp/wheels -c backend/constraints-v092.txt -r backend/requirements.txt -r backend/requirements-ocr.txt
& $python -m pip check
& $python -c "from trueintent.ocr_local import status; s=status(); print(s); assert s['available']"
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $PWD '.tmp/pw092b'
node frontend/node_modules/playwright/cli.js install chromium --no-shell
docker build -t trueintent:verify-v092 .
```

离线机复制同架构的 wheels、npm 缓存、Playwright 浏览器目录和预构建镜像。镜像可用 docker save 和 docker load 搬运。离线 npm ci 使用 --offline 并指定完整缓存。模型只从已安装包读取，状态接口核对三个文件的 SHA-256。真实 OCR 图例需要 Windows 微软雅黑或 Linux fonts-noto-cjk，Linux OpenCV 另需系统 libgl1、libglib2.0-0。缺模型、损坏、超时或无法分割时可继续人工操作。

## 验证

```powershell
& $python scripts/verify_v092.py --suite prepare --out reports/v092
& $python scripts/verify_v092.py --suite all-offline --out reports/v092
& $python scripts/verify_v092.py --suite field --manifest $env:TI_FIELD_MANIFEST --out $env:TI_PRIVATE_REPORTS
```

- 可分别选择 regression、browser、ocr、docker。每次有 UTC 时间和随机后缀，测试库与临时产物在 .tmp 下，保留历史证据。退出 0 表示该套件通过，1 表示断言失败，2 表示环境或证据不足。all-offline 汇总所有子套件。CI 托管执行结果须另查。
- 回归需要本地 Git 对象 8618c78f520da5689ed7b2970f6c86c244d81c51，用于独立子进程创建原版库和模型。浅克隆在准备阶段补全历史。旧外部数据测试仅在已有切片时执行，不为通过临时替换样本。浏览器默认自启临时服务，支持 CHROME_PATH、SIDEBAR_PATH、JOURNEY_URL、JOURNEY_OUTPUT 和 PYTHON_BINARY。verify 入口自动把结果指向本轮目录。只允许对隔离的测试服务指定 JOURNEY_URL。容器用独立项目、临时卷和回环随机端口，pull_policy=never，不改现有容器。
- 现场清单和现场输出放在仓库外，见[授权、冻结与标注](v092-field.md)。内置案例验证工程行为，不能作为商家验收或真人校准。

## 数据生命周期

| 环节 | 存放、用途和处理 |
|---|---|
| 采集 | 仅在获授权页面点击采集。先去除账户、地址、手机号、凭证编号和临时链接参数。扩展按范围在本机保存草稿，清理时同时处理浏览器存储和已下载报告 |
| 手机上传 | 工作台新会话分离 owner_token 和一次上传口令，二维码使用 URL 片段。上传端仅可访问指定会话，30 分钟失效，上传成功即作废，可提前撤销。旧客户端保留历史多次上传协议，限可信环境。LAN 仅在明确需要时启动，避免代理记录查询串 |
| 预览与脱敏 | 图片保存在指定 SQLite。遮挡会生成重新编码的派生图，原图与关联审计记录失效。必须先检查遮挡效果。服务器响应设置 no-store，不将原始图层嵌入派生图 |
| OCR | 仅允许已确认的脱敏派生图。数据库按图、框、方向、版本、视口与参数缓存，修订冲突返回 409。删除或重新遮挡使旧文本、逐屏报告与依赖绑定退役，只保留匿名摘要。已自行下载的副本、备份及受管模型文件需由持有人另行控制 |
| 盲测 | 自然模式只传当前可见素材、已知角色信息及本人记忆，读屏辅助另标。调用前核对模型地址与待发材料。宿主仅按当前任务读取脱敏图，禁止一并提供后续帧或后台账本 |
| 日志和导出 | 使用 --no-access-log，不在日志传密码和原始响应。下载含证据的报告仅存授权目录。报告摘要与绑定可追踪版本，不能证明纸质凭证真实。测试日志只用合成输入 |
| 保留与清理 | 默认不自动删除。显式设置 TRUEINTENT_MATERIAL_TTL_DAYS 为正整数后，启动时清理到期素材及依赖。清理前评估历史回放影响，备份独立受控。勿给其他用户共享同一操作系统账号 |

## 升级和回退

1. 生产升级前排空任务、停止写入。保存原版本源码、扩展、运行环境、SQLite 和同级 business-models、预测及回流目录。当前开发验证没有升级现用库。
2. 初次访问非空旧库时，SQLite backup 生成同目录的 .before092-随机值.bak 及同名 .json，记录版本、各表计数、完整性与 SHA-256。在事务中新建 ocr_cache、material_status 并设置 user_version=92。历史原表不追加位置字段。重复启动不重复备份，遇到更高版本拒绝。
3. 回退先停写并另存升级后的库和关联目录。以下例子要求 DB、BACKUP 和 RESTORED 指向人工选定的绝对路径，RESTORED 必须不存在。还原校验通过后，用旧版程序和原依赖指向恢复副本，同步恢复同一时点的模型和历史文件。旧程序不要直接打开升级后的库。

```python
from pathlib import Path
from contextlib import closing
import os, sqlite3
from trueintent.migration_v092 import backup, restore_copy
db = Path(os.environ["DB"]).resolve(strict=True)
with closing(sqlite3.connect(db)) as con:
    print(backup(con, db))
restore_copy(Path(os.environ["BACKUP"]), Path(os.environ["RESTORED"]))
```

4. 回退扩展使用保存的旧目录，独立保管新版草稿。OCR 可通过切回原虚拟环境停用。再次核对历史报告、绑定和模型摘要，切换后仍须保管新版归档。恢复旧备份可能同时恢复当时尚未删除的素材，应先执行保留期和访问审查。
