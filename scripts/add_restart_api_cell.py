from __future__ import annotations

import sys
import nbformat as nbf


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/add_restart_api_cell.py <notebook.ipynb>")
        raise SystemExit(1)
    path = sys.argv[1]
    nb = nbf.read(path, as_version=4)
    v4 = nbf.v4
    code = (
        "# 在笔记本内重启 Memory API（设置 Neo4j 连接并后台启动 uvicorn）\n"
        "import os, sys, time, json, signal, subprocess\n"
        "from pathlib import Path\n"
        "BASE = os.getenv('MEMORY_API_BASE', 'http://127.0.0.1:8000')\n"
        "API_HOST = os.getenv('MEMORY_API_HOST', '127.0.0.1')\n"
        "API_PORT = int(os.getenv('MEMORY_API_PORT', '8000'))\n"
        "# 1) 固定 Neo4j 连接：URI/USER 固定，PASSWORD 从环境读取\n"
        "NEO4J_URI = 'bolt://127.0.0.1:7687'\n"
        "NEO4J_USER = 'neo4j'\n"
        "# 安全加固：验证密码字符，避免注入攻击\n"
        "NEO4J_PASSWORD = os.getenv('NEO4J_PASSWORD', 'zhaoxiang973100')\n"
        "allowed_chars = set('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789@.-_')\n"
        "if not all(c in allowed_chars for c in NEO4J_PASSWORD):\n"
        "    raise ValueError('Invalid password characters (only alphanumeric, @, ., -, _ allowed)')\n"
        "print('Using Neo4j:', NEO4J_URI, NEO4J_USER, 'pwd_set=', bool(NEO4J_PASSWORD))\n"
        "art = Path('Experiment/.artifacts'); art.mkdir(parents=True, exist_ok=True)\n"
        "pid_file = art / 'memory_api.pid'\n"
        "out_file = art / 'memory_api.out'\n"
        "err_file = art / 'memory_api.err'\n"
        "# 2) 杀掉旧进程（如有）\n"
        "def _kill_existing():\n"
        "    if pid_file.exists():\n"
        "        try:\n"
        "            import psutil\n"
        "            pid = int(pid_file.read_text().strip())\n"
        "            print('Stopping old Memory API, pid=', pid)\n"
        "            # 安全加固：验证进程归属，避免误杀其他进程\n"
        "            try:\n"
        "                proc = psutil.Process(pid)\n"
        "                # 检查进程命令行是否包含uvicorn和我们的app\n"
        "                cmdline = ' '.join(proc.cmdline())\n"
        "                if 'uvicorn' in cmdline and 'modules.memory.api.server:app' in cmdline:\n"
        "                    proc.terminate()\n"
        "                    print('✅ Terminated correct process')\n"
        "                else:\n"
        "                    print('⚠️ PID exists but not our uvicorn process, skipping')\n"
        "            except psutil.NoSuchProcess:\n"
        "                print('ℹ️ Process already exited')\n"
        "            time.sleep(0.5)\n"
        "        except Exception as e:\n"
        "            print('Warn: failed to stop old pid:', e)\n"
        "        try:\n"
        "            pid_file.unlink(missing_ok=True)\n"
        "        except Exception:\n"
        "            pass\n"
        "_kill_existing()\n"
        "# 3) 启动新进程（后台）\n"
        "env = os.environ.copy()\n"
        "env['NEO4J_URI'] = NEO4J_URI\n"
        "env['NEO4J_USER'] = NEO4J_USER\n"
        "env['NEO4J_PASSWORD'] = NEO4J_PASSWORD\n"
        "cmd = [sys.executable, '-m', 'uvicorn', 'modules.memory.api.server:app', '--host', API_HOST, '--port', str(API_PORT)]\n"
        "print('Starting Memory API:', ' '.join(cmd))\n"
        "with open(out_file, 'ab') as fo, open(err_file, 'ab') as fe:\n"
        "    proc = subprocess.Popen(cmd, env=env, stdout=fo, stderr=fe, start_new_session=True)\n"
        "pid_file.write_text(str(proc.pid))\n"
        "# 4) 等待健康就绪\n"
        "import requests\n"
        "ok = False\n"
        "for i in range(30):\n"
        "    try:\n"
        "        r = requests.get(f'{BASE}/health', timeout=1.0)\n"
        "        if r.status_code == 200:\n"
        "            data = r.json()\n"
        "            g = (data.get('graph') or {}).get('status')\n"
        "            v = (data.get('vectors') or {}).get('status')\n"
        "            print('Health:', data)\n"
        "            if g == 'ok' and v in ('ok','unknown'):\n"
        "                ok = True\n"
        "                break\n"
        "    except Exception:\n"
        "        pass\n"
        "    time.sleep(0.5)\n"
        "print('API started pid=', proc.pid, 'ready=', ok)\n"
        "if not ok:\n"
        "    print('🚨 API未就绪，请查看日志:', err_file)\n"
    )
    # 替换已有 api-restart 单元或追加
    idx = None
    for i, c in enumerate(nb.cells):
        tags = (c.get('metadata') or {}).get('tags', [])
        if 'api-restart' in tags:
            idx = i
    if idx is None:
        nb.cells.append(v4.new_code_cell(metadata={'tags':['diag','api-restart']}, source=code))
    else:
        nb.cells[idx]['source'] = code
    try:
        nbf.validate(nb)
    except Exception:
        pass
    nbf.write(nb, path)
    print('Appended api-restart cell at end.')


if __name__ == '__main__':
    main()
