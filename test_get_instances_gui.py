"""GUI test for get_instances(). Run in the FreeCAD Python console.

Selects every returned (root, path) in the active document and checks that
FreeCAD reports the same selection back. Your selection is restored afterwards.
"""
import importlib
import sys

import FreeCAD as App
import FreeCADGui as Gui

FOLDER = "/home/ed/Claude-FreeCAD/getglobalplacement"
if FOLDER not in sys.path:
    sys.path.insert(0, FOLDER)
import get_instances as gi
importlib.reload(gi)


def selected(doc_name):
    return [(s.Object.Document.Name, s.Object.Name, path)
            for s in Gui.Selection.getSelectionEx(doc_name, 0)
            for path in (s.SubElementNames or [""])]


def run_test():
    doc = App.ActiveDocument
    saved = selected("*")
    problems = 0
    print("Testing", doc.Name)
    try:
        for obj in doc.Objects:
            instances = gi.get_instances(obj)
            print(obj.Name)
            if not instances or len(set(instances)) != len(instances):
                problems += 1
                print("    EMPTY OR DUPLICATED")
            for root, path in instances:
                Gui.Selection.clearSelection()
                Gui.Selection.addSelection(doc.Name, root.Name, path)
                got = selected("*")
                ok = got == [(doc.Name, root.Name, path)]
                problems += not ok
                base = root.getSubObject(path, retType=3).Base
                print("   ", (root.Name, path), tuple(base),
                      "OK" if ok else "MISMATCH %s" % got)
    finally:
        Gui.Selection.clearSelection()
        for item in saved:
            Gui.Selection.addSelection(*item)
    print("problems:", problems)


run_test()
