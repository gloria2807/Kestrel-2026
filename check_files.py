import os
base = r'C:\Users\nkema\OneDrive\Desktop\Kestrel-2026'
files = ['README.md', 'AGENT.md', 'SAFETY.md', '.env.example', '.agentware.toml', 'LICENSE', 'pyproject.toml']
print('File check:')
for f in files:
    p = os.path.join(base, f)
    exists = os.path.exists(p)
    status = 'YES' if exists else 'MISSING'
    print('  %s: %s' % (f, status))

# Also check key directories
for d in ['src/kestrel', 'trap_pack', 'tests']:
    full = os.path.join(base, d)
    if os.path.isdir(full):
        n = len(os.listdir(full))
        print('  %s: EXISTS (%d files)' % (d, n))
    else:
        print('  %s: MISSING' % d)