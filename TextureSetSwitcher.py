"""Texture Set Switcher 1.0 for Marmoset Toolbag 5. No external dependencies."""
import os
import traceback
import mset

SLOTS = ('displacement','surface','microsurface','albedo','diffusion','transmission',
         'reflectivity','reflection','clearCoatReflection','clearCoatMicrosurface',
         'clearCoatReflectivity','occlusion','emission','transparency','texture')

def norm(p):
    return os.path.normcase(os.path.abspath(os.path.normpath(p)))

def inside(path, root):
    try:
        return os.path.commonpath([norm(path), norm(root)]) == norm(root)
    except ValueError:
        return False

def texture_path(value):
    return str(value.path) if isinstance(value, mset.Texture) and value.path else ''

def scan(a, b, target):
    if not a or not b or not os.path.isdir(a) or not os.path.isdir(b):
        raise ValueError('Choose two existing folders.')
    if inside(a,b) or inside(b,a):
        raise ValueError('A and B must be separate, non-nested folders.')
    plan, missing, errors = [], [], []
    already = 0
    for mat in mset.getAllMaterials():
        for slot in SLOTS:
            sub = getattr(mat, slot, None)
            if sub is None:
                continue
            try:
                fields = sub.getFieldNames()
            except Exception as e:
                errors.append(f'{mat.name}/{slot}: {e}')
                continue
            for field in fields:
                try:
                    old = texture_path(sub.getField(field))
                    if not old or not os.path.isabs(old):
                        continue
                    if inside(old,target):
                        already += 1
                        continue
                    source = b if norm(target)==norm(a) else a
                    if not inside(old,source):
                        continue
                    new = os.path.join(target, os.path.relpath(old,source))
                    item = (str(mat.name),slot,field,old,new)
                    if not os.path.isfile(new) or not os.path.isfile(old):
                        missing.append(item)
                    else:
                        plan.append(item)
                except Exception as e:
                    errors.append(f'{mat.name}/{slot}/{field}: {e}')
    return plan, missing, errors, already

def resolve(item):
    name,slot,field,old,new = item
    mat = mset.findMaterial(name)
    if mat is None:
        raise RuntimeError('Material not found: '+name)
    return getattr(mat,slot)

def apply(plan):
    # Check everything before editing; reverse completed edits on failure.
    for item in plan:
        sub = resolve(item)
        if norm(texture_path(sub.getField(item[2]))) != norm(item[3]):
            raise RuntimeError('Texture changed since scan: '+str(item[:3]))
        if not os.path.isfile(item[4]) or not os.path.isfile(item[3]):
            raise RuntimeError('File missing: '+item[4])
    done = []
    try:
        for item in plan:
            sub = resolve(item)
            done.append(item)
            sub.setField(item[2],item[4])
            actual = texture_path(sub.getField(item[2]))
            if not actual or norm(actual)!=norm(item[4]):
                raise RuntimeError('Assignment not verified: '+str(item[:3]))
    except Exception as e:
        failed = []
        for item in reversed(done):
            try:
                sub = resolve(item)
                sub.setField(item[2],item[3])
                if norm(texture_path(sub.getField(item[2]))) != norm(item[3]):
                    raise RuntimeError('Restore not verified')
            except Exception as re:
                failed.append(str(item[:3])+': '+str(re))
        if failed:
            raise RuntimeError(str(e)+'\nRollback incomplete:\n'+'\n'.join(failed)) from e
        raise RuntimeError(str(e)+'\nCompleted edits rolled back.') from e

class Switcher:
    def __init__(self):
        self.win = mset.UIWindow('Texture Set Switcher 1.0')
        self.win.width = 650
        self.controls = []
        self.history = []
        self.label('Folder A (original texture root)')
        self.a = self.folder()
        self.label('Folder B (alternate texture root)')
        self.b = self.folder()
        self.label('Only file-backed material maps inside A or B are considered.')
        self.button('Scan A -> B', lambda: self.run('B',False))
        self.button('Scan B -> A', lambda: self.run('A',False))
        self.win.addReturn()
        self.button('Switch to A', lambda: self.run('A',True))
        self.button('Switch to B', lambda: self.run('B',True))
        self.button('Undo last switch', self.undo)
        self.win.addReturn()
        self.status = self.label('Ready. Select both folders.')
        self.label('Missing files block the entire switch. Details: Toolbag Console.')
        # Undo must never carry over to another loaded scene.
        mset.callbacks.onSceneLoaded = self.reset
        self.win.visible = True
    def add(self,c):
        self.controls.append(c)
        self.win.addElement(c)
        return c
    def label(self,text):
        c=mset.UILabel(); c.text=text; self.add(c); self.win.addReturn(); return c
    def button(self,text,fn):
        c=mset.UIButton(text); c.onClick=fn; return self.add(c)
    def folder(self):
        f=mset.UITextField(); f.width=490; self.add(f)
        def choose():
            p=mset.showOpenFolderDialog()
            if p: f.value=p
        self.button('Browse...',choose); self.win.addReturn(); return f
    def reset(self):
        self.history=[]
        self.status.text='Scene loaded. Undo history cleared.'
    def report(self,msg):
        self.status.text=msg.split('\n')[0]
        print('[Texture Set Switcher] '+msg)
    def error(self,e):
        traceback.print_exc()
        self.report(str(e))
        mset.showOkDialog('Texture Set Switcher',str(e)[:3500])
    def run(self,which,commit):
        try:
            a=self.a.value.strip().strip('"'); b=self.b.value.strip().strip('"')
            target=a if which=='A' else b
            plan,missing,errors,already=scan(a,b,target)
            summary=f'{len(plan)} matched slots / {len(set(x[0] for x in plan))} materials / {len(missing)} missing / {len(errors)} scan errors / {already} already at target'
            self.report(summary)
            for x in plan: print('MATCH',x)
            for x in missing: print('MISSING',x)
            for x in errors: print('ERROR',x)
            if missing or errors:
                mset.showOkDialog('Switch blocked',summary+'\nSee Console for details. No changes made.')
                return
            if not commit or not plan:
                mset.showOkDialog('Scan result',summary+'\nNo changes made.')
                return
            apply(plan)
            self.history.append(plan)
            self.report(f'Switched to {which}: {len(plan)} slots.')
            mset.refreshUI()
        except Exception as e: self.error(e)
    def undo(self):
        try:
            if not self.history:
                self.report('Nothing to undo.'); return
            plan=[(n,s,f,new,old) for n,s,f,old,new in reversed(self.history[-1])]
            apply(plan)
            self.history.pop()
            self.report(f'Undone: {len(plan)} slots restored.')
            mset.refreshUI()
        except Exception as e: self.error(e)

if __name__ == '__main__':
    switcher = Switcher()
