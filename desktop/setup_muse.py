"""Interactive first-run setup for the unpacked Windows distribution."""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    print('MUSE Desktop · 首次安装推理环境\n')
    print('安装位置：', ROOT)
    print('将联网获取并校验 Fit 主模型、Q8 视觉投影（共约 13.68 GB）及官方 CUDA 引擎。')
    print('请先阅读《使用说明.txt》中的硬件要求和上游许可。请退出面板、停止推理后再安装。')
    print('安装不会启动服务。以后启动模型时，API 会监听所有 IPv4 网卡，且无需认证。\n')
    print('1  日常加速（推荐）：另下载编译工具并构建 MAX，需要 Git for Windows，建议预留 40 GiB。')
    print('2  仅官方引擎：不编译，建议预留 25 GiB；安装后请选择「原版引擎」或「长文处理」。')
    print('0  取消，不联网。')
    try:
        choice = input('确认接受相关许可并开始安装？请输入 1 或 2，直接回车取消：').strip()
    except EOFError:
        choice = ''
    if choice not in ('1', '2'):
        print('已取消。')
        return 0
    tools = ['curl.exe', 'nvidia-smi.exe']
    if choice == '1':
        tools.append('git.exe')
    missing = [name for name in tools if not shutil.which(name)]
    if missing:
        print('未找到以下命令，请检查驱动、工具和 PATH 后重试：', ', '.join(missing))
        return 1
    command = [sys.executable, '-B', '-X', 'utf8', '-u', str(ROOT / 'tools/bootstrap.py')]
    if choice == '1':
        command.append('--build')
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode:
        print('安装未完成。请检查上方错误、网络和剩余空间；请勿跳过校验或覆盖冲突文件。')
        return result.returncode
    mode = '日常加速（推荐）' if choice == '1' else '原版引擎'
    print(f'安装成功。请打开 MUSE Desktop 文件夹中的 MUSE Desktop.exe，选择「{mode}」并启动模型。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
