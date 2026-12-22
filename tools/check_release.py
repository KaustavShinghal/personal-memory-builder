"""Check that the shipped guides, tool schemas and local capabilities agree."""
import json
from pathlib import Path
import re
import sys
import subprocess
import tomllib
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import builder as b


def require(test, message):
    if not test:
        raise SystemExit(message)


def main():
    write = sys.argv[1:] == ['--write']
    require(write or not sys.argv[1:], 'Use --write to update the generated files')
    cap = b.read_json(ROOT / 'capabilities.json')
    v = cap['version']
    catalog = b.mcp.dispatch(None, 'tools/list', {})
    server = b.mcp.dispatch(None, 'initialize', {'protocolVersion':'2025-06-18'})['serverInfo']
    project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf8'))['project']
    readme = (ROOT / 'README.md').read_text(encoding='utf8')
    require(v == b.VERSION == server['version'] == project['version'] and v in readme, 'Version drift')
    require(cap['license'] == project['license'] == 'Apache-2.0' and (ROOT/'LICENSE').is_file(), 'License drift')
    require(cap['tools'] == len(catalog['tools']) == 23 and cap['transport']=='stdio', 'Catalog drift')
    require(all(t['annotations']['readOnlyHint'] and not t['annotations']['openWorldHint'] for t in catalog['tools']), 'Read-only hints')
    require(set(cap['sources'])=={'chatgpt','claude','codex'} and all(s in readme.lower() for s in cap['sources']), 'Input drift')
    require(all(term in readme.lower() for term in ['plaintext','no api key','provider','python 3.11','hosting','stdio']), 'Missing boundaries')
    require(project['requires-python']=='>=3.11' and not project['dependencies'],'Core dependency drift')
    require(len(set(i['id'] for i in cap['features']))==len(cap['features']),'Duplicate capabilities')
    lines=['# Capability reference', '', 'Personal Memory Builder '+v+' · '+cap['license']+' · '+cap['transport'],
           '',cap['requires']+'. '+cap['network'], '', 'Test context: '+cap['environment']+'.',
           'See [observed results and limitations](RESULTS.md). Each test is a synthetic check. The catalog marks optional and excluded features separately.',
           '', '| Feature | Status | Scope | Limit |','|---|---|---|---|']
    for i in cap['features']:
        require((ROOT/i['evidence']).is_file() and i['evidence'].startswith('docs/'), 'Missing feature evidence')
        lines.append('| [{}]({}) | {} | {} | {} |'.format(i['id'],i['evidence'][5:],i['status'],i['scope'],i['limit']))
    lines+=['','## Verification commands','','Run from the source folder. The optional encoder tests simulate model inference.','',
            '~~~text',*dict.fromkeys(i['check'] for i in cap['features'] if i['check'].startswith('python')),'~~~','',
            '[Machine-readable features](../capabilities.json) · [MCP schemas](tools.json) · [Tool guide](TOOLS.md)','']
    files={'CAPABILITIES.md':'\n'.join(lines),'tools.json':json.dumps(catalog,ensure_ascii=False,indent=2)+'\n'}
    for name,body in files.items():
        target=ROOT/'docs'/name
        if write:
            target.write_text(body,encoding='utf8',newline='\n')
        require(target.read_text(encoding='utf8')==body,'Generated reference out of date: '+name)
    if write:
        return
    # A source ZIP has no Git metadata. In a checkout reject unreviewed tracked paths.
    if (ROOT/'.git').exists():
        listed = {line.split('  ', 1)[1] for line in (ROOT/'SHA256SUMS.txt').read_text('utf8').splitlines()}
        tracked = subprocess.check_output(['git','ls-files','-z'], cwd=ROOT).decode('utf8').split('\0')
        require(set(tracked[:-1]) == listed | {'SHA256SUMS.txt'}, 'Tracked files differ from release manifest')
    require(cap==b.read_json(ROOT/'site'/'capabilities.json'),'Rebuild the static site')
    for doc in ROOT.rglob('*.md'):
        if any(part in {'.git','.venv','build'} for part in doc.relative_to(ROOT).parts):
            continue
        text=doc.read_text(encoding='utf8')
        require(len(re.findall(r'^\x60{3}',text,re.M))%2==0,'Unbalanced fence in '+doc.name)
        for url in re.findall(r'\]\(([^()\s]+)\)',text):
            if url.startswith(('https://','http://','#')):
                continue
            target=(doc.parent/unquote(url.split('#',1)[0])).resolve()
            require(target.is_relative_to(ROOT) and target.exists(),'Broken local link in '+doc.name+': '+url)
    print('Release documentation, features and schemas agree with', v)


if __name__=='__main__':
    main()
