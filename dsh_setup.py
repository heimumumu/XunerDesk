"""Add one native status plugin to one DeepSeek Harness profile."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time

from agent_sync import ROOT

BEGIN = '# BEGIN XUNER DSH '
END = '# END XUNER DSH'
PLUGIN = ROOT / 'dsh-xuner'


def profiles():
    return Path(os.getenv('DSH_HOME') or Path.home() / '.dsh') / 'profiles'


def patch_yaml(original, entry, events, remove):
    # Do not reserialize Cordis-specific YAML tags or unrelated plugins.
    bom = '\ufeff' if original.startswith('\ufeff') else ''
    text = original[len(bom):]
    nl = '\r\n' if '\r\n' in text else '\n'
    if BEGIN in text or END in text:
        if text.count(BEGIN) != 1 or text.count(END) != 1:
            raise ValueError('醺儿配置标记不完整，请检查备份。')
        match = re.search(r'(?m)^# BEGIN XUNER DSH (list|empty|plain) ([0-9a-f]{16})\r?\n'
                          r'([\s\S]*?)^# END XUNER DSH[ \t]*(?:\r?\n|$)', text)
        if not match or digest(match[3]) != match[2]:
            raise ValueError('醺儿配置段已被其他程序修改，原文件保持不变。')
        prefix, suffix = text[:match.start()], text[match.end():]
        if match[1] == 'plain' and prefix.endswith(nl):
            prefix = prefix[:-len(nl)]
        if match[1] == 'empty' and not suffix.strip():
            prefix += '[]' + nl
        if suffix.strip() and prefix and not prefix.endswith('\n'):
            prefix += nl
        text = prefix + suffix
    elif remove:
        return original
    if remove:
        if not any(s.strip() and not s.lstrip().startswith('#') for s in text.splitlines()):
            text += '[]' + nl
        return bom + text

    meaningful = [s for s in text.splitlines() if s.strip() and not s.lstrip().startswith('#')]
    if re.search(r'(?m)^\s*-?\s*id:\s*["\x27]?xuner-status\b', text):
        raise ValueError('已有同名插件，请先核对配置。')
    mode = 'list'
    if len(meaningful) == 1 and meaningful[0].strip() == '[]':
        text = re.sub(r'(?m)^[ \t]*\[\][ \t]*\r?\n?', '', text)
        mode = 'empty'
    elif meaningful and (not meaningful[0].startswith('- ') or
                         any(s.strip() in ('---', '...') for s in meaningful)):
        raise ValueError('需要常规的 Cordis YAML 列表，未更改原配置。')
    if text and not text.endswith('\n'):
        text += nl
        if mode != 'empty':
            mode = 'plain'
    plugin = json.dumps(entry.resolve().as_posix(), ensure_ascii=False)
    folder = json.dumps(events.resolve().as_posix(), ensure_ascii=False)
    body = nl.join(['- insert:', '    - id: xuner-status', '      name: ' + plugin,
                    '      config:', '        eventsDir: ' + folder, ''])
    return bom + text + BEGIN + mode + ' ' + digest(body) + nl + body + END + nl


def digest(body):
    return hashlib.sha256(body.replace('\r\n', '\n').encode()).hexdigest()[:16]


def update_dsh(profile, events, remove=False):
    profile = Path(profile).resolve()
    config = profile / 'cordis.patch.yml'
    if not (profile / 'package.json').is_file() or config.is_symlink():
        raise ValueError('请选择已初始化的 Harness 配置目录，需包含 package.json。')
    manifest = json.loads((profile / 'package.json').read_text(encoding='utf-8-sig'))
    if not isinstance(manifest, dict) or not isinstance(manifest.get('dsh'), dict) or \
            'profile' not in manifest['dsh']:
        raise ValueError('该目录不是 DeepSeek Harness 的 profile。')
    raw = config.read_bytes() if config.exists() else None
    source = (raw or b'').decode('utf-8')
    files = {} if remove else {n: (PLUGIN / n).read_bytes() for n in ('index.mjs', 'package.json')}
    version = hashlib.sha256(b''.join(files.values())).hexdigest()[:16]
    bundle = profile / ('xuner-status-' + version)
    updated = patch_yaml(source, bundle / 'index.mjs', events, remove)
    if not remove:
        if bundle.is_symlink():
            raise ValueError('目标插件目录是链接，已停止写入。')
        bundle.mkdir(exist_ok=True)
        for name, content in files.items():
            target = bundle / name
            if target.is_symlink():
                raise ValueError('目标文件是链接，已停止写入。')
            if target.exists():
                if target.read_bytes() != content:
                    raise ValueError('已安装的插件文件有改动，已保留原文件。')
            else:
                with target.open('xb') as out:
                    out.write(content)
    if updated == source:
        return '配置无需变更'
    if raw is not None:
        shutil.copy2(config, config.with_name(config.name + f'.xuner-{time.time_ns()}.bak'))
    with tempfile.NamedTemporaryFile(dir=profile, delete=False) as tmp:
        path = Path(tmp.name)
        tmp.write(updated.encode('utf-8'))
    try:
        if (config.read_bytes() if config.exists() else None) != raw:
            raise ValueError('配置发生变化，请重试。')
        os.replace(path, config)
    finally:
        path.unlink(missing_ok=True)
    return ('已取消加载插件。请重启对应的 Harness 实例。' if remove else
            '已接入。请重启对应的 Harness 实例，发送任务后查看状态来源。')
